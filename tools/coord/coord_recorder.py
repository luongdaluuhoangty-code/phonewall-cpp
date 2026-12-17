#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
ADB Coordinate Recorder v2 - Tool tìm tọa độ click / vuốt / delay cho toolclick
================================================================================
Dùng để:
- Chụp màn hình thiết bị (có thể tự làm mới liên tục)
- Click trên ảnh để lấy tọa độ TAP / kéo để tạo SWIPE / nhấn giữ / lấy màu pixel
- Rê chuột: xem tọa độ, % màn hình, màu pixel, kính lúp phóng to
- Ghi chạm thật trên máy (TAP, vuốt, nhấn giữ + khoảng chờ)
- Chạy thử lệnh ngay trên máy, thử template trên ảnh đang chụp
- LOOP / LABEL / GOTO / PIXEL_IF / LONG_PRESS
- Undo / Redo, kéo-thả sắp xếp, tự lưu nháp, file gần đây
- Xuất ra file .txt để chạy trên toolclick.py (có thể scale sang độ phân giải khác)
- Ảnh + toạ độ: TAP_IF / WAIT_TAP_IF / IF_IMG_AT (chỉ bấm khi ảnh hiện ĐÚNG chỗ), ghi chạm kèm ảnh

Yêu cầu: pip install pillow
Khuyến nghị: pip install opencv-python numpy (để thử template / chạy thử FIND_TAP)
"""

import os
import sys
import re
import time
import json
import copy
import random
import collections
import shutil
import socket
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox, simpledialog
from io import BytesIO

try:
    from PIL import Image, ImageTk
    PIL_AVAILABLE = True
except ImportError:
    PIL_AVAILABLE = False

if PIL_AVAILABLE:
    try:
        RS_LANCZOS = Image.Resampling.LANCZOS
        RS_NEAREST = Image.Resampling.NEAREST
    except AttributeError:  # Pillow < 9.1
        RS_LANCZOS = Image.LANCZOS
        RS_NEAREST = Image.NEAREST

try:
    import numpy as np
    import cv2
    CV2_AVAILABLE = True
except Exception:
    CV2_AVAILABLE = False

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


def _reload_cv2():
    global CV2_AVAILABLE, np, cv2
    import importlib
    importlib.invalidate_caches()
    import numpy as np
    import cv2
    CV2_AVAILABLE = True
    return True



# =====================================================================
# Đường dẫn & config
# =====================================================================
if getattr(sys, "frozen", False):
    APP_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    APP_DIR = os.path.dirname(os.path.abspath(__file__))


def _pick_config_path():
    """Config dùng chung với toolclick: ưu tiên file cạnh tool, nếu không có thì file ở thư mục hiện tại."""
    p_app = os.path.join(APP_DIR, "adb_gui_config.json")
    p_cwd = os.path.abspath("adb_gui_config.json")
    if os.path.exists(p_app) or not os.path.exists(p_cwd):
        return p_app
    return p_cwd


CONFIG_FILE = _pick_config_path()


def _user_dir(name):
    bases = [os.path.expanduser("~"), os.environ.get("TEMP") or os.environ.get("TMP") or ".", "."]
    for base in bases:
        p = os.path.join(base, name)
        try:
            os.makedirs(p, exist_ok=True)
            return p
        except Exception:
            continue
    return "."


APP_VERSION = "v2.8 (13/12 ảnh + toạ độ: TAP_IF / WAIT_TAP_IF / IF_IMG_AT)"
TEMPLATES_DIR = _user_dir("toolclick_templates")
DATA_DIR = _user_dir(".coord_recorder")
AUTOSAVE_FILE = os.path.join(DATA_DIR, "autosave.json")
LAST_SCREEN_FILE = os.path.join(DATA_DIR, "last_screen.png")   # ảnh màn hình máy lúc tắt tool
RECENT_FILE = os.path.join(DATA_DIR, "recent.json")  # file riêng, không đụng adb_gui_config.json của toolclick


def load_recent():
    try:
        with open(RECENT_FILE, "r", encoding="utf-8") as f:
            data = json.load(f)
        return [p for p in data if isinstance(p, str)]
    except Exception:
        return []


def save_recent(lst):
    try:
        with open(RECENT_FILE, "w", encoding="utf-8") as f:
            json.dump(lst[:10], f, ensure_ascii=False, indent=2)
    except Exception:
        pass


MARKER_MODES = ("Tất cả các bước", "Chỉ bước đang chọn", "3 bước mới ghi")


def load_config():
    if os.path.exists(CONFIG_FILE):
        try:
            with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                return json.load(f)
        except Exception:
            pass
    return {}


def save_config(data):
    try:
        with open(CONFIG_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f, indent=2, ensure_ascii=False)
    except Exception:
        pass


# Tên máy dùng chung cho View Phone / toolclick / Coord Recorder (file device_names.py để cùng thư mục)
sys.path.insert(0, APP_DIR)
try:
    import device_names as DN
    DN.register_legacy_config(CONFIG_FILE, mirror=False)  # chỉ nhập tên cũ, không ghi vào config của toolclick
except Exception as _e:
    DN = None
    print(f"[device_names] Không dùng được tên chung ({_e}) — dùng tên riêng trong {CONFIG_FILE}")


def get_nickname(serial):
    if DN:
        return DN.get_name(serial)
    return load_config().get("nicknames", {}).get(serial, "")


def set_nickname(serial, name):
    if DN:
        DN.set_name(serial, name)
        return
    cfg = load_config()
    cfg.setdefault("nicknames", {})
    if name and name.strip():
        cfg["nicknames"][serial] = name.strip()
    else:
        cfg["nicknames"].pop(serial, None)
    save_config(cfg)


# =====================================================================
# ADB
# =====================================================================
ADB_PATH = "adb"
PLATFORM_TOOLS_ADB = r"C:\platform-tools\adb.exe"
NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
DEVICE_PORTS = {}  # serial -> port ADB server tìm thấy máy đó
ADB_WARN = ""     # cảnh báo khi adb 2 tool khác phiên bản


def load_adb_path():
    global ADB_PATH
    path = load_config().get("adb_path", "adb")
    if path:
        ADB_PATH = path


load_adb_path()


def get_adb_exe():
    """ADB trong config > platform-tools > adb.exe cạnh tool > 'adb' trong PATH (cùng thứ tự với toolclick/PhoneWall)."""
    p = (ADB_PATH or "").strip().strip('"')
    if p and p.lower() not in ("adb", "adb.exe"):
        if os.path.isdir(p):
            p = os.path.join(p, "adb.exe" if os.name == "nt" else "adb")
        if os.path.isfile(p):
            return p
    if os.path.isfile(PLATFORM_TOOLS_ADB):
        return PLATFORM_TOOLS_ADB
    local = os.path.join(APP_DIR, "adb.exe")
    return local if os.path.isfile(local) else "adb"


def adb_base(serial=None):
    cmd = [get_adb_exe()]
    port = DEVICE_PORTS.get(serial)
    if port and port != 5037:
        cmd += ["-P", str(port)]
    if serial:
        cmd += ["-s", serial]
    return cmd


def run_cmd(args, timeout=20, binary=False):
    try:
        if binary:
            return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                  timeout=timeout, creationflags=NO_WINDOW)
        return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                              text=True, encoding="utf-8", errors="ignore",
                              timeout=timeout, creationflags=NO_WINDOW)
    except Exception as e:
        return subprocess.CompletedProcess(args, 1, b"" if binary else "", str(e))


def adb(serial, *args, timeout=20, binary=False):
    return run_cmd(adb_base(serial) + list(args), timeout=timeout, binary=binary)


if DN:
    DN.set_adb_command(adb_base)  # dùng đúng adb.exe / port khi đọc serial phần cứng


ADB_SCAN_PORTS = (5037,)   # 1 adb server chung cho PhoneWall / toolclick / Coord


def _port_open(port):
    """Cổng có ĐÚNG adb server đang chạy không (hỏi 'host:version' → 'OKAY'); 5040 có thể là dịch vụ Windows."""
    try:
        with socket.create_connection(("127.0.0.1", port), timeout=0.3) as s:
            s.settimeout(0.6)
            s.sendall(b"000chost:version")
            return s.recv(4) == b"OKAY"
    except OSError:
        return False


def list_devices():
    """Liệt kê thiết bị từ tất cả port ADB đang có server, nhớ port của từng máy."""
    devs = []
    exe = get_adb_exe()
    print(f"[ADB] Using: {exe}")
    global ADB_WARN
    ADB_WARN = ""
    for port in ADB_SCAN_PORTS:
        if port != 5037 and not _port_open(port):
            continue                      # 'adb -P <cổng> devices' tự bật server mới → giành máy của PhoneWall/toolclick
        r = run_cmd([exe, "-P", str(port), "devices"], timeout=5)
        err = (r.stderr or "") + (r.stdout or "")
        if "doesn't match" in err or "out of date" in err:
            ADB_WARN = ("adb của Coord khác phiên bản adb của View Phone/toolclick → 2 bên tranh nhau, "
                        "máy chập chờn. Dùng CHUNG 1 file adb.exe cho cả 3 tool.")
        for line in (r.stdout or "").strip().splitlines()[1:]:
            parts = line.split()
            if len(parts) >= 2 and parts[1].lower() == "device":
                serial = parts[0]
                if len(serial) > 4 and serial not in devs:
                    devs.append(serial)
                    DEVICE_PORTS[serial] = port
    print(f"[ADB] Found {len(devs)} devices")
    return devs


_WM_CACHE = {}


def get_screen_size(serial, max_age=0.0):
    """wm size của máy. max_age > 0: dùng lại kết quả hỏi trong vòng max_age giây (đỡ 1 lệnh adb mỗi bước)."""
    if max_age > 0:
        c = _WM_CACHE.get(serial)
        if c and time.time() - c[0] < max_age:
            return c[1]
    r = adb(serial, "shell", "wm", "size", timeout=8)
    out = (r.stdout or "") + (r.stderr or "")
    m = re.search(r"Override size:\s*(\d+)x(\d+)", out) or re.search(r"(\d+)x(\d+)", out)
    res = (int(m.group(1)), int(m.group(2))) if m else None
    if res:
        _WM_CACHE[serial] = (time.time(), res)
    return res


def screencap_bytes(serial):
    """Chụp màn hình thiết bị, trả về bytes PNG."""
    p = adb(serial, "exec-out", "screencap", "-p", timeout=15, binary=True)
    if p.returncode == 0 and p.stdout and len(p.stdout) > 1000:
        return p.stdout
    # Fallback: lưu ra sdcard rồi đọc về
    tmp = f"/sdcard/cap_{int(time.time() * 1000)}.png"
    adb(serial, "shell", "screencap", "-p", tmp, timeout=10)
    time.sleep(0.3)
    p = adb(serial, "exec-out", "cat", tmp, timeout=15, binary=True)
    adb(serial, "shell", "rm", "-f", tmp, timeout=5)
    if p.returncode == 0 and p.stdout and len(p.stdout) > 1000:
        return p.stdout
    return None


_RAW_OK = {}  # serial -> False nếu máy không hỗ trợ chụp dạng thô


def screencap_raw(serial):
    """Chụp dạng thô (không nén PNG trên điện thoại) → nhanh hơn 2-4 lần, hợp để xem trực tiếp."""
    if _RAW_OK.get(serial) is False:
        return None
    p = adb(serial, "exec-out", "screencap", timeout=10, binary=True)
    data = p.stdout if p.returncode == 0 else b""
    if not data or len(data) < 16:
        _RAW_OK[serial] = False
        return None
    w = int.from_bytes(data[0:4], "little")
    h = int.from_bytes(data[4:8], "little")
    if not (100 <= w <= 5000 and 100 <= h <= 5000):
        _RAW_OK[serial] = False
        return None
    for hdr in (12, 16):                       # Android 9: 12 byte đầu, Android 10+: 16 byte
        if len(data) - hdr == w * h * 4:
            try:
                img = Image.frombuffer("RGBA", (w, h), data[hdr:], "raw", "RGBA", 0, 1).convert("RGB")
                _RAW_OK[serial] = True
                return img
            except Exception:
                break
    _RAW_OK[serial] = False
    return None


# Kênh hình trực tiếp scrcpy (dùng chung file scrcpy_link.py + scrcpy-server của toolclick): ảnh đổi gần như tức thì
try:
    import scrcpy_link as _SL
except Exception:
    _SL = None
SCRCPY_OK = False
SCRCPY_WHY = "không có file scrcpy_link.py cạnh Coord"


def init_scrcpy():
    global SCRCPY_OK, SCRCPY_WHY
    if _SL is None:
        return False
    try:
        _SL.adb_prefix = lambda serial: adb_base(serial)
        _SL.real_size = lambda serial: get_screen_size(serial)
        _SL.log = lambda *a: print("[scrcpy]", *a)
        if not _SL.server_file():
            SCRCPY_WHY = "thiếu file scrcpy-server cạnh Coord / D:\\view"
            return False
        if not getattr(_SL, "AV_OK", False):
            SCRCPY_WHY = "thiếu thư viện PyAV (pip install av)"
            return False
        _SL.configure(enabled=True)
        SCRCPY_OK = True
    except Exception as e:
        SCRCPY_WHY = f"lỗi scrcpy: {e}"
        SCRCPY_OK = False
    return SCRCPY_OK


def scrcpy_link(serial, wait=0.0):
    if not SCRCPY_OK or not serial:
        return None
    try:
        return _SL.get(serial, wait)
    except Exception:
        return None


def grab_scrcpy(serial, wait=0.0):
    link = scrcpy_link(serial, wait)
    if link is None:
        return None
    try:
        fr = link.frame()
        if fr is None:
            return None
        import numpy as _np
        return Image.fromarray(_np.ascontiguousarray(fr[:, :, ::-1]))   # BGR → RGB
    except Exception:
        return None


def grab_screen(serial, fast=False, live=False):
    if live:
        img = grab_scrcpy(serial)
        if img is not None:
            return img
    if fast:
        img = screencap_raw(serial)
        if img is not None:
            return img
    raw = screencap_bytes(serial)
    if not raw:
        return None
    try:
        return Image.open(BytesIO(raw)).convert("RGB")
    except Exception:
        return None


def same_image(a, b):
    """Màn hình gần như không đổi (so ảnh thu nhỏ) → khỏi vẽ lại, đỡ nháy."""
    if a is None or b is None or a.size != b.size:
        return False
    try:
        from PIL import ImageChops
        ta = a.resize((90, 180), RS_NEAREST)
        tb = b.resize((90, 180), RS_NEAREST)
        diff = ImageChops.difference(ta, tb).convert("L")
        return max(diff.getextrema()) < 12
    except Exception:
        return False


KEYCODES = {
    "ENTER": 66, "BACK": 4, "HOME": 3, "DEL": 67, "BACKSPACE": 67, "ESC": 111, "ESCAPE": 111,
    "MENU": 82, "TAB": 61, "RECENT": 187, "APP_SWITCH": 187, "POWER": 26, "SPACE": 62,
    "VOLUME_UP": 24, "VOLUME_DOWN": 25, "SEARCH": 84, "UP": 19, "DOWN": 20, "LEFT": 21, "RIGHT": 22,
}


def keycode_of(key):
    k = str(key).strip().upper()
    if k.isdigit():
        return k
    if k.startswith("KEYCODE_"):
        return k
    return str(KEYCODES[k]) if k in KEYCODES else "KEYCODE_" + k


def adb_text_escape(s):
    out = []
    for ch in s:
        if ch == " ":
            out.append("%s")
        elif ch in "\\\"'`$&|;<>()*?~#![]{}":
            out.append("\\" + ch)
        else:
            out.append(ch)
    return "".join(out)


def mask_path(p):
    """Mặt nạ của ảnh mẫu: cùng tên + '.mask.png' (trắng = so, đen = bỏ qua phần hình động). Dùng chung với toolclick."""
    return os.path.splitext(p)[0] + ".mask.png"


def make_motion_mask(crops, thr=30, grow=2):
    """Từ nhiều khung hình (ảnh PIL cùng cỡ) của cùng 1 ô → mặt nạ: điểm nào đổi > thr giữa các khung = đen (bỏ qua).
    Trả về (ảnh mask PIL 'L', % bị bỏ) hoặc (None, %) nếu ô đứng yên hẳn / động gần hết."""
    if not crops or len(crops) < 2:
        return None, 0.0
    try:
        from PIL import ImageChops, ImageFilter
        size = crops[0].size
        gs = [c.convert("L").resize(size) for c in crops]
        lo, hi = gs[0], gs[0]
        for g in gs[1:]:
            lo, hi = ImageChops.darker(lo, g), ImageChops.lighter(hi, g)
        rng = ImageChops.difference(hi, lo)
        moving = rng.point(lambda v: 255 if v > thr else 0)
        if grow:
            moving = moving.filter(ImageFilter.MaxFilter(grow * 2 + 1))
        hist = moving.histogram()
        pct = 100.0 * hist[255] / float(max(1, size[0] * size[1]))
        if pct < 3.0 or pct > 80.0:
            return None, pct
        return moving.point(lambda v: 0 if v else 255), pct
    except Exception as e:
        print(f"[MASK] {e}")
        return None, 0.0


def gray_small(img, k=0.25):
    """Ảnh PIL → mảng xám thu nhỏ (numpy) để so chuyển động."""
    g = img.convert("L")
    g = g.resize((max(1, int(g.width * k)), max(1, int(g.height * k))))
    return np.asarray(g, dtype=np.int16)


def _edge_img(bgr):
    """Ảnh màu → ảnh đường viền đã làm mềm: bỏ qua màu / độ sáng, chỉ so hình dạng (EDGE)."""
    g = cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY) if bgr.ndim == 3 else bgr
    e = cv2.Canny(cv2.GaussianBlur(g, (3, 3), 0), 50, 150)
    e = cv2.dilate(e, np.ones((3, 3), np.uint8), iterations=1)
    return cv2.GaussianBlur(e, (5, 5), 0)


def scale_steps(sc):
    """SCALE=(lo, hi) → các cỡ cần thử (giống toolclick: bước ~0.05, 3–9 cỡ)."""
    if not sc:
        return [1.0]
    lo, hi = float(sc[0]), float(sc[1])
    n = max(3, min(9, int(round((hi - lo) / 0.05)) + 1))
    return [lo + (hi - lo) * k / (n - 1) for k in range(n)]


def match_template(screen_pil, tpl_path, tpl_scale=1.0, edge=False, scales=None):
    """Trả về (score, (x, y, w, h)) của vị trí khớp nhất, hoặc None.
    tpl_scale: thu/phóng ảnh mẫu khi máy khác độ phân giải với máy cắt mẫu.
    scales: (lo, hi) — nút phóng to / thu nhỏ: thử thêm nhiều cỡ quanh tpl_scale, lấy cỡ khớp nhất."""
    if scales:
        best = None
        for s_ in scale_steps(scales):
            r_ = match_template(screen_pil, tpl_path, tpl_scale * s_, edge)
            if r_ is not None and (best is None or r_[0] > best[0]):
                best = r_
        return best
    if not CV2_AVAILABLE or screen_pil is None or not tpl_path or not os.path.isfile(tpl_path):
        return None
    try:
        tpl = cv2.imdecode(np.fromfile(tpl_path, dtype=np.uint8), cv2.IMREAD_COLOR)  # hỗ trợ đường dẫn tiếng Việt
        if tpl is not None and abs(tpl_scale - 1.0) > 0.01:
            tpl = cv2.resize(tpl, (max(1, int(tpl.shape[1] * tpl_scale)), max(1, int(tpl.shape[0] * tpl_scale))),
                             interpolation=cv2.INTER_AREA if tpl_scale < 1 else cv2.INTER_LINEAR)
        scr = cv2.cvtColor(np.array(screen_pil.convert("RGB")), cv2.COLOR_RGB2BGR)
        if tpl is None or tpl.shape[0] > scr.shape[0] or tpl.shape[1] > scr.shape[1]:
            return None
        if edge:
            scr, tpl = _edge_img(scr), _edge_img(tpl)
        res = None
        mp = mask_path(tpl_path)
        if os.path.isfile(mp):                          # có mặt nạ → bỏ qua phần hình động khi so
            m = cv2.imdecode(np.fromfile(mp, dtype=np.uint8), cv2.IMREAD_GRAYSCALE)
            if m is not None:
                m = cv2.resize(m, (tpl.shape[1], tpl.shape[0]), interpolation=cv2.INTER_NEAREST)
                m = np.where(m > 127, 255, 0).astype(np.uint8)
                if (m > 0).mean() >= 0.15:
                    try:
                        res = cv2.matchTemplate(scr, tpl, cv2.TM_CCOEFF_NORMED,
                                                mask=cv2.merge([m, m, m]) if tpl.ndim == 3 else m)
                        res = np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)
                        res = np.clip(res, -1.0, 1.0)
                    except Exception:
                        res = None
        if res is None:
            res = cv2.matchTemplate(scr, tpl, cv2.TM_CCOEFF_NORMED)
        res = np.nan_to_num(res, nan=0.0, posinf=0.0, neginf=0.0)     # vùng 1 màu → NaN
        _, max_val, _, max_loc = cv2.minMaxLoc(res)
        h, w = tpl.shape[:2]
        return float(max_val), (int(max_loc[0]), int(max_loc[1]), int(w), int(h))
    except Exception as e:
        print(f"[MATCH] {e}")
        return None


# =====================================================================
# Dùng chung với toolclick / View Phone: số thứ tự máy + hiệu chỉnh 📐 theo dòng máy
# =====================================================================
def _shared_dir():
    d = os.environ.get("TOOLCLICK_SHARED_DIR") or os.path.join(os.path.expanduser("~"), "toolclick_shared")
    try:
        os.makedirs(d, exist_ok=True)
    except Exception:
        pass
    return d


_JSON_CACHE = {}


def _shared_json(name):
    p = os.path.join(_shared_dir(), name)
    try:
        mt = os.path.getmtime(p)
    except OSError:
        return {}
    hit = _JSON_CACHE.get(p)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        with open(p, "r", encoding="utf-8") as f:
            data = json.load(f) or {}
    except Exception:
        data = {}
    _JSON_CACHE[p] = (mt, data)
    return data


# ----------------------------------------------------------------------
# 🔧 Đồng bộ máy: so cài đặt màn hình của mọi máy với 1 máy mẫu + đo lệch giao diện game
# ----------------------------------------------------------------------
SYNC_KEYS = (   # (nhóm settings, khoá, tên hiển thị) — khoá máy không có thì đọc ra "null" → bỏ qua
    ("system", "font_scale", "Cỡ chữ"),
    ("global", "navigation_bar_gesture_while_hidden", "Điều hướng cử chỉ (Samsung)"),
    ("global", "navigationbar_hide_bar_enabled", "Nút ẩn thanh điều hướng (Samsung)"),
    ("global", "navigation_bar_gesture_hint", "Gợi ý cử chỉ (Samsung)"),
    ("secure", "navigation_mode", "Kiểu điều hướng (Android 10+)"),
    ("global", "window_animation_scale", "Hiệu ứng cửa sổ"),
    ("global", "transition_animation_scale", "Hiệu ứng chuyển cảnh"),
    ("global", "animator_duration_scale", "Thời lượng hiệu ứng"),
    ("system", "accelerometer_rotation", "Tự xoay"),
    ("system", "user_rotation", "Hướng xoay"),
)


def scan_display(serial):
    """Đọc 1 lần (1 lệnh adb shell): wm size / density + các khoá SYNC_KEYS."""
    cmd = "wm size; wm density; " + "; ".join(f"echo @{ns}/{k}=$(settings get {ns} {k})" for ns, k, _ in SYNC_KEYS)
    r = adb(serial, "shell", cmd, timeout=15)
    out = (r.stdout or "") if r.returncode == 0 else ""
    d = {"ok": bool(out), "phys": "", "size": "", "phys_dpi": "", "dpi": "", "keys": {}}
    for ln in out.splitlines():
        ln = ln.strip()
        m = re.match(r"(Physical|Override) size:\s*(\d+x\d+)", ln)
        if m:
            d["phys" if m.group(1) == "Physical" else "size"] = m.group(2)
        m = re.match(r"(Physical|Override) density:\s*(\d+)", ln)
        if m:
            d["phys_dpi" if m.group(1) == "Physical" else "dpi"] = m.group(2)
        m = re.match(r"@(\w+)/(\w+)=(.*)", ln)
        if m:
            v = m.group(3).strip()
            d["keys"][f"{m.group(1)}/{m.group(2)}"] = "" if v in ("null", "") else v
    d["size_eff"] = d["size"] or d["phys"]
    d["dpi_eff"] = d["dpi"] or d["phys_dpi"]
    return d


def _same_ratio(a, b):
    try:
        (w1, h1), (w2, h2) = [tuple(int(v) for v in x.split("x")) for x in (a, b)]
        return abs(w1 / h1 - w2 / h2) < 0.01
    except Exception:
        return False


def display_diffs(ref, d):
    """Danh sách khác biệt (tên, máy mẫu, máy này) — chỉ những thứ làm lệch toạ độ / thời gian."""
    out = []
    if not (ref.get("ok") and d.get("ok")):
        return out
    if ref["size_eff"] != d["size_eff"]:
        out.append(("Độ phân giải", ref["size_eff"], d["size_eff"]))
    if ref["dpi_eff"] != d["dpi_eff"]:
        out.append(("DPI (thu phóng màn hình)", ref["dpi_eff"], d["dpi_eff"]))
    for ns, k, name in SYNC_KEYS:
        a, b = ref["keys"].get(f"{ns}/{k}", ""), d["keys"].get(f"{ns}/{k}", "")
        if a and a != b:
            out.append((name, a, b or "(chưa đặt)"))
    return out


def apply_display(serial, ref, d):
    """Đặt máy giống máy mẫu: wm size / density (chỉ khi cùng tỉ lệ gốc) + settings put. Trả về danh sách đã làm."""
    done = []
    if ref["size_eff"] != d["size_eff"]:
        if _same_ratio(ref["phys"] or ref["size_eff"], d["phys"] or d["size_eff"]):
            if d["phys"] == ref["size_eff"]:
                adb(serial, "shell", "wm", "size", "reset", timeout=10)
            else:
                adb(serial, "shell", "wm", "size", ref["size_eff"], timeout=10)
            done.append(f"độ phân giải → {ref['size_eff']}")
        else:
            done.append(f"⚠ BỎ QUA độ phân giải: màn gốc khác tỉ lệ ({d['phys']} vs {ref['phys']})")
    if ref["dpi_eff"] != d["dpi_eff"] and ref["dpi_eff"]:
        if d["phys_dpi"] == ref["dpi_eff"]:
            adb(serial, "shell", "wm", "density", "reset", timeout=10)
        else:
            adb(serial, "shell", "wm", "density", ref["dpi_eff"], timeout=10)
        done.append(f"DPI → {ref['dpi_eff']}")
    for ns, k, name in SYNC_KEYS:
        a, b = ref["keys"].get(f"{ns}/{k}", ""), d["keys"].get(f"{ns}/{k}", "")
        if a and a != b:
            adb(serial, "shell", "settings", "put", ns, k, a, timeout=10)
            done.append(f"{name} → {a}")
    return done


def layout_offset(ref_img, img, tol=8):
    """So giao diện 2 máy đang ở CÙNG 1 màn hình game: tìm dải trên + dải dưới của máy mẫu trên máy kia.
    Trả về (dy_trên, dy_dưới, dx, điểm) theo pixel của máy mẫu; None = không giống (khác màn hình)."""
    if not CV2_AVAILABLE or ref_img is None or img is None:
        return None
    W = 360
    rw, rh = ref_img.size
    k = W / rw
    a = np.asarray(ref_img.convert("L").resize((W, max(1, int(rh * k)))))
    iw, ih = img.size
    b = np.asarray(img.convert("L").resize((W, max(1, int(ih * W / iw)))))
    H = a.shape[0]
    res = []
    for y0, y1 in ((0.12, 0.32), (0.68, 0.88)):
        crop = a[int(H * y0):int(H * y1), int(W * 0.12):int(W * 0.88)]
        if crop.shape[0] >= b.shape[0] or crop.shape[1] >= b.shape[1] or crop.std() < 4:
            res.append(None)
            continue
        m = cv2.matchTemplate(b, crop, cv2.TM_CCOEFF_NORMED)
        _, sc, _, loc = cv2.minMaxLoc(m)
        res.append((round((loc[1] - int(H * y0)) / k), round((loc[0] - int(W * 0.12)) / k), sc))
    if not any(r and r[2] >= 0.6 for r in res):
        return None
    top, bot = res
    return {"top": top[0] if top and top[2] >= 0.6 else None,
            "bot": bot[0] if bot and bot[2] >= 0.6 else None,
            "dx": max((r for r in res if r), key=lambda r: r[2])[1],
            "score": max(r[2] for r in res if r)}


def device_numbers(devs):
    """Số thứ tự máy y như View Phone (#n); máy chưa có số → xếp sau theo serial."""
    m = {str(k): int(v) for k, v in (_shared_json("device_order.json").get("order") or {}).items()}
    out = {s: m[s] for s in devs if s in m}
    nxt = max(list(m.values()) + [0]) + 1
    for s in sorted(x for x in devs if x not in out):
        out[s] = nxt
        nxt += 1
    return out


_MODEL = {}


def device_model(serial):
    if serial not in _MODEL:
        r = adb(serial, "shell", "getprop", "ro.product.model", timeout=8)
        if r.returncode != 0:
            return ""
        _MODEL[serial] = (r.stdout or "").strip()
    return _MODEL[serial]


def calib_for(serial):
    data = _shared_json("model_calib.json")
    c = (data.get("serial") or {}).get(serial)
    if c is None:
        c = (data.get("model") or {}).get(device_model(serial))
    return c if isinstance(c, dict) else None


def to_device(a, x, y, screen, serial=None, calib=True):
    """Toạ độ trong script → toạ độ thật trên máy (quy đổi độ phân giải + hiệu chỉnh 📐 như toolclick)."""
    x, y = scale_xy(a.get("res"), screen, x, y)
    if calib and serial and screen and screen[0] and screen[1]:
        c = calib_for(serial)
        if c:
            x = (c.get("ax", 1.0) * (x / screen[0]) + c.get("bx", 0.0)) * screen[0]
            y = (c.get("ay", 1.0) * (y / screen[1]) + c.get("by", 0.0)) * screen[1]
            x = max(0, min(int(screen[0]) - 1, int(round(x))))
            y = max(0, min(int(screen[1]) - 1, int(round(y))))
    return int(x), int(y)


def avg_color(img, x, y, r=2):
    """Màu trung bình ô (2r+1)x(2r+1) quanh (x, y) của ảnh PIL → (R, G, B). Ít bị nhiễu hơn 1 pixel."""
    w, h = img.size
    x, y = max(0, min(w - 1, int(x))), max(0, min(h - 1, int(y)))
    box = (max(0, x - r), max(0, y - r), min(w, x + r + 1), min(h, y + r + 1))
    px = list(img.crop(box).convert("RGB").getdata())
    n = max(1, len(px))
    return tuple(int(round(sum(p[k] for p in px) / n)) for k in range(3))


def color_diff(rgb, hex_color):
    """Độ lệch lớn nhất giữa 3 kênh R/G/B so với màu đã lưu."""
    try:
        r2, g2, b2 = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    except Exception:
        return 999
    return max(abs(rgb[0] - r2), abs(rgb[1] - g2), abs(rgb[2] - b2))


def color_match(rgb, hex_color, tol):
    try:
        r2, g2, b2 = int(hex_color[0:2], 16), int(hex_color[2:4], 16), int(hex_color[4:6], 16)
    except Exception:
        return False
    r, g, b = rgb[:3]
    return abs(r - r2) <= tol and abs(g - g2) <= tol and abs(b - b2) <= tol


# =====================================================================
# Mô hình script: đọc / xuất (dùng chung cho mọi chức năng mở file)
# =====================================================================
AT_TYPES = ("tap_if", "wait_tap_if", "if_img_at")      # ảnh + toạ độ (toolclick v2.5+)
COORD_TYPES = ("tap", "swipe", "long_press", "tap_random", "pixel_if", "tap_color", "wait_still", "tap_motion",
               "tap_colors", "if_colors", "screen_def", "pinch") + AT_TYPES
PATH_KEYS = ("path", "then", "else", "success", "fail")
IMAGE_TYPES = ("find_tap", "wait_tap", "watch_tap", "if_img", "find_include") + AT_TYPES
META_PREFIX = "#@acts "
HEADER_PREFIXES = ("# Auto-generated", "# Screen:", "# Device:")


def tap_slop(sw, sh):
    """Ngón tay xê dịch dưới mức này vẫn tính là CHẠM (không phải vuốt): ~6% cạnh ngắn (65px ở máy 1080)."""
    return max(30, 0.06 * min(sw or 1080, sh or 1920))


def scale_xy(res, target, x, y):
    """Đổi tọa độ từ độ phân giải res sang target (nếu khác), rồi kẹp trong màn hình."""
    x, y = float(x), float(y)
    if res and target and res[0] and res[1] and (res[0], res[1]) != (target[0], target[1]):
        x = x * target[0] / res[0]
        y = y * target[1] / res[1]
    x, y = int(round(x)), int(round(y))
    if target:
        x = max(0, min(int(target[0]) - 1, x))
        y = max(0, min(int(target[1]) - 1, y))
    return x, y


def match_end(actions, i):
    """Tìm END_LOOP khớp với LOOP ở vị trí i (nếu thiếu thì trả về phần tử cuối)."""
    depth = 0
    for k in range(i, len(actions)):
        t = actions[k].get("type")
        if t == "loop":
            depth += 1
        elif t == "end_loop":
            depth -= 1
            if depth == 0:
                return k
    return len(actions) - 1


def expand_loops(actions):
    """Trải phẳng các khối LOOP n ... END_LOOP (lồng nhau được)."""
    out = []
    i = 0
    while i < len(actions):
        a = actions[i]
        t = a.get("type")
        if t == "loop":
            j = match_end(actions, i)
            body = actions[i + 1:j] if actions[j].get("type") == "end_loop" and j > i else actions[i + 1:j + 1]
            inner = expand_loops(body)
            for _ in range(max(1, int(a.get("count", 1) or 1))):
                out.extend(copy.deepcopy(inner))
            i = j + 1
        elif t == "end_loop":
            i += 1
        else:
            out.append(a)
            i += 1
    return out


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


def parse_line(line):
    """Đọc 1 dòng lệnh toolclick → action dict. Không nhận ra thì giữ nguyên dạng 'raw'."""
    parts = line.split()
    if not parts:
        return None
    op = parts[0].upper()
    n = len(parts)
    rest = line.split(None, 1)[1] if n >= 2 else ""
    try:
        if op == "TAP" and n >= 3:
            return {"type": "tap", "x": int(parts[1]), "y": int(parts[2])}
        if op == "TAP_RANDOM_POINTS" and n >= 3:
            nums = [int(v) for v in parts[1:]]
            pts = [[nums[k], nums[k + 1]] for k in range(0, len(nums) - 1, 2)]
            if pts:
                return {"type": "tap_random", "points": pts}
        if op in ("SWIPE", "SWIPE_CURVE") and n >= 5:
            x1, y1, x2, y2 = (int(v) for v in parts[1:5])
            dur = int(parts[5]) if n >= 6 else 400
            if op == "SWIPE" and (x1, y1) == (x2, y2):
                return {"type": "long_press", "x": x1, "y": y1, "ms": dur}
            return {"type": "swipe", "x1": x1, "y1": y1, "x2": x2, "y2": y2,
                    "dur": dur, "curve": op == "SWIPE_CURVE"}
        if op == "LONG_PRESS" and n >= 3:
            return {"type": "long_press", "x": int(parts[1]), "y": int(parts[2]),
                    "ms": int(parts[3]) if n >= 4 else 800}
        if op == "SLEEP" and n >= 2:
            return {"type": "sleep", "ms": int(float(parts[1]))}
        if op in ("WAIT_R_S", "SLEEP_R_S") and n >= 3:
            return {"type": "wait_r", "min": float(parts[1]), "max": float(parts[2])}
        if op == "KEY" and n >= 2:
            return {"type": "key", "key": parts[1].upper()}
        if op == "TEXT" and n >= 2:
            return {"type": "text", "text": rest}
        if op == "NOTIFY_AFTER" and n >= 2:
            return {"type": "notify_after", "time": parts[1], "msg": " ".join(parts[2:])}
        if op in ("FIND_TAP", "FIND_TAP_IF") and n >= 2:
            return {"type": "find_tap", "path": parts[1],
                    "min_score": float(parts[2]) if n >= 3 else 0.65}
        if op == "WAIT_TAP" and n >= 2:
            return {"type": "wait_tap", "path": parts[1],
                    "min_score": float(parts[2]) if n >= 3 else 0.65,
                    "timeout": int(float(parts[3])) if n >= 4 else 0}
        if op == "WATCH_TAP" and n >= 2:
            return {"type": "watch_tap", "path": parts[1],
                    "min_score": float(parts[2]) if n >= 3 else 0.65}
        if op == "FIND_INCLUDE" and n >= 4:
            return {"type": "find_include", "path": parts[1], "min_score": float(parts[2]),
                    "success": parts[3], "fail": parts[4] if n >= 5 else ""}
        if op == "INCLUDE" and n >= 2:
            return {"type": "include", "path": rest}
        if op in ("IF_IMG", "IF") and n >= 4:
            return {"type": "if_img", "path": parts[1], "min_score": float(parts[2]),
                    "then": parts[3], "else": parts[4] if n >= 5 else ""}
        if op == "PIXEL_IF" and n >= 6:
            color = parts[3].lstrip("#").upper()
            int(color, 16)
            return {"type": "pixel_if", "x": int(parts[1]), "y": int(parts[2]), "color": color,
                    "tol": int(parts[4]), "then": parts[5], "else": parts[6] if n >= 7 else ""}
        if op == "WAIT_STILL" and n >= 4:
            v = [float(q) for q in parts[1:6]]
            return {"type": "wait_still", "x": int(v[0]), "y": int(v[1]), "radius": int(v[2]),
                    "timeout": v[3] if len(v) > 3 else 5.0, "thr": v[4] if len(v) > 4 else 0.1}
        if op == "TAP_MOTION" and n >= 4:
            a = {"type": "tap_motion", "x": int(float(parts[1])), "y": int(float(parts[2])),
                 "radius": int(float(parts[3])), "timeout": 5.0, "area": 150, "lead": 0, "fallback": False}
            nums = []
            for tk_ in parts[4:]:
                if tk_.upper().startswith("LEAD="):
                    a["lead"] = int(float(tk_[5:]))
                elif tk_.upper() == "FB":
                    a["fallback"] = True
                elif tk_.lower().endswith(".txt"):
                    a["fail"] = tk_
                else:
                    nums.append(float(tk_))
            if nums:
                a["timeout"] = nums[0]
            if len(nums) > 1:
                a["area"] = int(nums[1])
            return a
        if op in ("TAP_COLOR", "WAIT_TAP_COLOR") and n >= 5:
            color = parts[3].lstrip("#").upper()
            int(color, 16)
            a = {"type": "tap_color", "x": int(float(parts[1])), "y": int(float(parts[2])), "color": color[:6],
                 "tol": int(float(parts[4])), "timeout": 0.0, "fallback": False}
            rest_ = parts[5:]
            if op == "WAIT_TAP_COLOR" and rest_:
                a["timeout"] = float(rest_[0])
                rest_ = rest_[1:]
            for tk_ in rest_:
                if tk_.upper() == "FB":
                    a["fallback"] = True
                elif tk_.lower().endswith(".txt"):
                    a["fail"] = tk_
            return a
        if op in ("TAP_IF", "WAIT_TAP_IF", "IF_IMG_AT") and n >= 4:
            tps_ = [q for q in parts[1].split("|") if q]
            a = {"type": op.lower(), "path": tps_[0], "x": int(float(parts[2])), "y": int(float(parts[3])),
                 "exact": False}
            if len(tps_) > 1:
                a["alts"] = tps_[1:]                    # nhiều ảnh cho 1 nút (a.png|b.png)
            nums, files = [], []
            for tk_ in parts[4:]:
                if tk_.upper() == "XY":
                    a["exact"] = True
                elif tk_.upper() == "FB":                  # không thấy ảnh vẫn bấm toạ độ
                    a["fallback"] = True
                elif tk_.upper().startswith("OFF="):        # ảnh mẫu nằm lệch khỏi điểm chạm (né hình động)
                    ox, oy = tk_[4:].split(",")
                    a["off"] = [int(float(ox)), int(float(oy))]
                elif tk_.upper() == "STILL":                # chờ vùng quanh nút đứng yên rồi mới tìm
                    a["still"] = True
                elif tk_.upper() == "EDGE":                 # ảnh thường không khớp → thử theo đường viền
                    a["edge"] = True
                elif tk_.upper().startswith("GONE="):       # bấm xong nút phải biến mất
                    a["gone"] = float(tk_[5:])
                elif tk_.upper().startswith("SCALE="):      # nút phóng to / thu nhỏ
                    lo_, _, hi_ = tk_[6:].partition("-")
                    lo_, hi_ = float(lo_), float(hi_ or lo_)
                    a["scale"] = [max(0.5, min(lo_, hi_)), min(2.0, max(lo_, hi_))]
                elif tk_.upper().startswith("CONFIRM="):    # thấy n khung liên tiếp mới bấm
                    a["confirm"] = max(1, min(5, int(float(tk_[8:]))))
                elif tk_.upper().startswith("LEAD="):       # vật đang chạy → bấm đón đầu
                    a["lead"] = int(float(tk_[5:]))
                elif tk_.upper().startswith("COL="):        # hoặc đúng màu tại điểm chạm cũng bấm
                    cv_ = tk_[4:].split(",")
                    int(cv_[0].lstrip("#"), 16)
                    a["color"] = cv_[0].lstrip("#").upper()[:6]
                    a["ctol"] = int(float(cv_[1])) if len(cv_) > 1 else 30
                elif tk_.lower().endswith(".txt"):
                    files.append(tk_)
                else:
                    nums.append(float(tk_))
            keys = ("timeout", "radius", "min_score") if op == "WAIT_TAP_IF" else ("radius", "min_score")
            dfl = {"timeout": 10, "radius": 60, "min_score": 0.75}
            for k_i, k in enumerate(keys):
                a[k] = nums[k_i] if k_i < len(nums) else dfl[k]
            a["radius"] = int(a["radius"])
            if op == "WAIT_TAP_IF":
                a["fail"] = files[0] if files else ""
            if op == "IF_IMG_AT":
                a["then"] = files[0] if files else ""
                a["else"] = files[1] if len(files) > 1 else ""
            return a
        if op in ("TAP_COLORS", "WAIT_TAP_COLORS") and n >= 5:
            a = {"type": "tap_colors", "x": int(float(parts[1])), "y": int(float(parts[2])),
                 "tol": int(float(parts[3])), "timeout": 0.0, "fallback": False, "fail": ""}
            rest0 = parts[4:]
            if op == "WAIT_TAP_COLORS" and rest0 and not PT_RE.match(rest0[0]):
                a["timeout"] = float(rest0[0])
                rest0 = rest0[1:]
            pts, rest_ = split_pts(rest0)
            if not pts:
                raise ValueError("thiếu điểm màu")
            a["points"] = pts
            for tk_ in rest_:
                if tk_.upper() == "FB":
                    a["fallback"] = True
                elif tk_.upper().startswith("GONE="):
                    a["gone"] = float(tk_[5:])
                elif tk_.upper().startswith("CONFIRM="):
                    a["confirm"] = max(1, min(5, int(float(tk_[8:]))))
                elif tk_.lower().endswith(".txt"):
                    a["fail"] = tk_
            return a
        if op == "STATE_MAX" and n >= 3:
            return {"type": "state_max", "name": parts[1] if parts[1] in ("?", "*") else screen_name(parts[1]),
                    "sec": max(1.0, float(parts[2]))}
        if op == "STATE_WATCH" and n >= 2:
            return {"type": "state_watch", "sec": max(1.0, float(parts[1]))}
        if op == "ON_FAIL" and n >= 2:
            return {"type": "on_fail", "fail": parts[1], "times": int(float(parts[2])) if n >= 3 else 3}
        if op == "IF_COLORS" and n >= 4:
            pts, rest_ = split_pts(parts[2:])
            if not pts:
                raise ValueError("thiếu điểm màu")
            files = [q for q in rest_ if q == "-" or q.lower().endswith(".txt")]
            return {"type": "if_colors", "tol": int(float(parts[1])), "points": pts,
                    "then": files[0] if files and files[0] != "-" else "",
                    "else": files[1] if len(files) > 1 and files[1] != "-" else ""}
        if op == "SCREEN_DEF" and n >= 4:
            if parts[2].upper() == "IMG" and n >= 8:
                return {"type": "screen_def", "name": parts[1], "path": parts[3], "x": int(float(parts[4])),
                        "y": int(float(parts[5])), "radius": int(float(parts[6])), "min_score": float(parts[7]),
                        **({"edge": True} if any(q.upper() == "EDGE" for q in parts[8:]) else {})}
            pts, _ = split_pts(parts[3:])
            if not pts:
                raise ValueError("thiếu điểm màu")
            return {"type": "screen_def", "name": parts[1], "tol": int(float(parts[2])), "points": pts}
        if op == "WAIT_SCREEN" and n >= 2:
            return {"type": "wait_screen", "name": parts[1], "timeout": float(parts[2]) if n >= 3 else 10.0,
                    "fail": parts[3] if n >= 4 and parts[3].lower().endswith(".txt") else ""}
        if op == "SCREEN_SWITCH" and n >= 3:
            a = {"type": "screen_switch", "timeout": float(parts[1]), "map": [], "else": ""}
            for tk_ in parts[2:]:
                k_, _, v_ = tk_.partition("=")
                if not v_:
                    continue
                if k_.upper() == "ELSE":
                    a["else"] = v_
                else:
                    a["map"].append([k_, v_])
            return a
        if op in APP_OPS and n >= 2:
            a = {"type": "app", "op": op, "pkg": parts[1]}
            if op in ("APP_RESTART", "ENSURE_APP"):
                a["wait"] = float(parts[2]) if n >= 3 else 8.0
            return a
        if op == "PINCH" and n >= 5:
            v = [float(q) for q in parts[1:7]]
            return {"type": "pinch", "x": int(v[0]), "y": int(v[1]), "d1": int(v[2]), "d2": int(v[3]),
                    "ms": int(v[4]) if len(v) > 4 else 500, "angle": int(v[5]) if len(v) > 5 else 0}
        if op == "LOOP" and n >= 2:
            return {"type": "loop", "count": int(parts[1])}
        if op in ("END_LOOP", "ENDLOOP") and n == 1:
            return {"type": "end_loop"}
        if op == "LABEL" and n >= 2:
            return {"type": "label", "label": parts[1]}
        if op == "GOTO" and n >= 2:
            return {"type": "goto", "label": parts[1], "count": int(parts[2]) if n >= 3 else 1}
    except (ValueError, IndexError):
        pass
    return {"type": "raw", "line": line}


def _find_file(p, base_dir=None):
    """Đường dẫn tuyệt đối của file template/script (tương đối, trong templates/, hoặc thư mục ảnh mẫu chung)."""
    if os.path.isabs(p) and os.path.exists(p):
        return p
    cands = []
    if base_dir:
        if not os.path.isabs(p):
            cands.append(os.path.join(base_dir, p))
        cands.append(os.path.join(base_dir, "templates", os.path.basename(p)))
    cands.append(os.path.join(TEMPLATES_DIR, os.path.basename(p)))
    for c in cands:
        if os.path.isfile(c):
            return os.path.abspath(c)
    return None


def resolve_paths(a, base_dir=None):
    """Tìm lại file template/script nếu đường dẫn tương đối hoặc đã bị chuyển máy."""
    if isinstance(a.get("alts"), list):               # ảnh phụ a.png|b.png: tìm như ảnh chính
        a["alts"] = [(_find_file(q, base_dir) or q) if isinstance(q, str) and q else q for q in a["alts"]]
    for pair in a.get("map") or []:                    # SCREEN_SWITCH: tên=script.txt
        if isinstance(pair, list) and len(pair) == 2 and pair[1] and not os.path.isabs(pair[1]) and base_dir:
            cand = os.path.join(base_dir, pair[1])
            if os.path.isfile(cand):
                pair[1] = os.path.abspath(cand)
    for k in PATH_KEYS:
        p = a.get(k)
        if not p or not isinstance(p, str):
            continue
        if os.path.isabs(p) and os.path.exists(p):
            continue
        cands = []
        if base_dir:
            if not os.path.isabs(p):
                cands.append(os.path.join(base_dir, p))
            cands.append(os.path.join(base_dir, "templates", os.path.basename(p)))
        cands.append(os.path.join(TEMPLATES_DIR, os.path.basename(p)))
        for c in cands:
            if os.path.isfile(c):
                a[k] = os.path.abspath(c)
                break


def parse_script_lines(lines, base_dir=None):
    actions = []
    res = None
    lines = [l.rstrip("\r\n") for l in lines]
    i = 0
    while i < len(lines):
        line = lines[i].strip()
        i += 1
        if not line:
            continue
        if line.startswith(META_PREFIX):
            # Dòng meta: chứa nguyên action gốc (tên, ghi chú, LOOP...) → khôi phục chính xác
            try:
                _, cnt, js = line.split(" ", 2)
                group = json.loads(js)
                if isinstance(group, list):
                    actions.extend(g for g in group if isinstance(g, dict) and "type" in g)
                    i += int(cnt)
                    continue
            except Exception:
                pass
            continue
        if line.startswith("#"):
            m = re.match(r"#\s*Screen:\s*(\d+)\s*x\s*(\d+)", line)
            if m:
                res = [int(m.group(1)), int(m.group(2))]
                continue
            if line.startswith("#@") or line.startswith(HEADER_PREFIXES):
                continue
            txt = line[1:].strip()
            if txt:
                actions.append({"type": "note", "text": txt})
            continue
        a = parse_line(line)
        if not a:
            continue
        if res and a["type"] in COORD_TYPES:
            a["res"] = list(res)
        actions.append(a)
    for a in actions:
        resolve_paths(a, base_dir)
    return actions


def parse_script_file(path):
    with open(path, "r", encoding="utf-8-sig", errors="replace") as f:
        lines = f.readlines()
    return parse_script_lines(lines, os.path.dirname(os.path.abspath(path)))


def safe_name(name):
    return re.sub(r"\s+", "_", name.strip())


def copy_template(src, ctx, res=None):
    """Copy template vào thư mục templates/ cạnh file .txt, trả về đường dẫn tương đối.
    Xuất theo độ phân giải khác lúc chụp → ảnh mẫu được thu/phóng cùng tỉ lệ với toạ độ
    (không thì FIND trên máy đích không khớp)."""
    out_dir = ctx.get("out_dir")
    if not src:
        return src
    if not os.path.isfile(src):
        ctx["warnings"].append(f"Không thấy ảnh: {src}")
        return src
    if not out_dir:
        return src
    src_res = tuple(res or ctx.get("screen") or ())
    tgt = tuple(ctx.get("target") or ())
    ratio = 1.0
    if len(src_res) == 2 and len(tgt) == 2 and src_res != tgt and src_res[0] > 0:
        ratio = tgt[0] / float(src_res[0])
    cache = ctx.setdefault("_tpl_cache", {})
    key = (src, round(ratio, 4))
    if key in cache:
        return cache[key]
    name = safe_name(os.path.basename(src))
    if abs(ratio - 1.0) > 1e-3:
        stem, ext = os.path.splitext(name)
        name = f"{stem}_{tgt[0]}x{tgt[1]}{ext or '.png'}"
    dest_dir = os.path.join(out_dir, "templates")
    dest = os.path.join(dest_dir, name)
    try:
        os.makedirs(dest_dir, exist_ok=True)
        if abs(ratio - 1.0) > 1e-3:
            im = Image.open(src)
            nw, nh = max(1, int(round(im.width * ratio))), max(1, int(round(im.height * ratio)))
            im.resize((nw, nh), RS_LANCZOS).save(dest)
        elif os.path.abspath(src) != os.path.abspath(dest):
            shutil.copy2(src, dest)
        msrc, mdst = mask_path(src), mask_path(dest)    # mặt nạ đi kèm ảnh mẫu
        if os.path.isfile(msrc) and os.path.abspath(msrc) != os.path.abspath(mdst):
            if abs(ratio - 1.0) > 1e-3:
                mi = Image.open(msrc)
                mi.resize((max(1, int(round(mi.width * ratio))), max(1, int(round(mi.height * ratio)))),
                          RS_NEAREST).save(mdst)
            else:
                shutil.copy2(msrc, mdst)
        rel = "templates/" + name
    except Exception as e:
        ctx["warnings"].append(f"Không copy được {src}: {e}")
        rel = src
    cache[key] = rel
    return rel


def script_ref(p, ctx, multi=False):
    if p and multi and " " in p:
        ctx["warnings"].append(f"Đường dẫn có dấu cách, toolclick có thể đọc sai: {p}")
    return p


def action_lines(a, ctx):
    """1 action → các dòng lệnh toolclick."""
    t = a.get("type")
    res = a.get("res")
    tgt = ctx.get("target") or res or ctx.get("screen")

    def S(x, y):
        return scale_xy(res, tgt, x, y)

    if t == "tap":
        x, y = S(a["x"], a["y"])
        if ctx.get("random_tap"):
            ta = int(ctx.get("touch_area", 8))
            pts = []
            for _ in range(5):
                px, py = scale_xy(None, tgt, x + random.randint(-ta, ta), y + random.randint(-ta, ta))
                pts.append(f"{px} {py}")
            return [f"TAP_RANDOM_POINTS {' '.join(pts)}"]
        return [f"TAP {x} {y}"]
    if t == "swipe":
        x1, y1 = S(a["x1"], a["y1"])
        x2, y2 = S(a["x2"], a["y2"])
        op = "SWIPE_CURVE" if a.get("curve") else "SWIPE"
        if op == "SWIPE" and (x1, y1) == (x2, y2):
            x2 += 1  # tránh bị đọc lại thành nhấn giữ
        return [f"{op} {x1} {y1} {x2} {y2} {a.get('dur', 400)}"]
    if t == "long_press":
        x, y = S(a["x"], a["y"])
        if ctx.get("native_long"):
            ctx["needs"].add("LONG_PRESS")
            return [f"LONG_PRESS {x} {y} {a.get('ms', 800)}"]
        return [f"SWIPE {x} {y} {x} {y} {a.get('ms', 800)}"]  # vuốt tại chỗ = nhấn giữ
    if t == "tap_random":
        pts = [S(p[0], p[1]) for p in a.get("points", [])]
        return [f"TAP_RANDOM_POINTS {' '.join(f'{x} {y}' for x, y in pts)}"] if pts else []
    if t == "sleep":
        return [f"SLEEP {int(a.get('ms', 1000))}"]
    if t == "wait_r":
        return [f"WAIT_R_S {a.get('min', 0.5)} {a.get('max', 1.5)}"]
    if t == "key":
        return [f"KEY {a.get('key', 'BACK')}"]
    if t == "text":
        return [f"TEXT {a.get('text', '')}"]
    if t == "notify_after":
        return [f"NOTIFY_AFTER {a.get('time', '0')} {a.get('msg', 'Alert')}"]
    if t == "find_tap":
        return [f"FIND_TAP_IF {copy_template(a.get('path', ''), ctx, res)} {a.get('min_score', 0.65)}"]
    if t == "wait_tap":
        return [f"WAIT_TAP {copy_template(a.get('path', ''), ctx, res)} {a.get('min_score', 0.65)} {a.get('timeout', 0)}"]
    if t == "watch_tap":
        return [f"WATCH_TAP {copy_template(a.get('path', ''), ctx, res)} {a.get('min_score', 0.65)}"]
    if t == "find_include":
        line = (f"FIND_INCLUDE {copy_template(a.get('path', ''), ctx, res)} {a.get('min_score', 0.65)} "
                f"{script_ref(a.get('success', ''), ctx, True)}")
        if a.get("fail"):
            line += f" {script_ref(a['fail'], ctx, True)}"
        return [line]
    if t == "include":
        return [f"INCLUDE {a.get('path', '')}"]
    if t == "if_img":
        line = (f"IF_IMG {copy_template(a.get('path', ''), ctx, res)} {a.get('min_score', 0.65)} "
                f"{script_ref(a.get('then', ''), ctx, True)}")
        if a.get("else"):
            line += f" {script_ref(a['else'], ctx, True)}"
        return [line]
    if t in AT_TYPES:
        x, y = S(a["x"], a["y"])
        ratio = (tgt[0] / float(res[0])) if (res and tgt and res[0]) else 1.0
        r = max(5, int(round(float(a.get("radius", 60)) * ratio)))
        tpl = copy_template(a.get("path", ""), ctx, a.get("tpl_res") or res)
        for alt in a.get("alts") or []:                # nhiều ảnh cho 1 nút
            if alt:
                tpl += "|" + copy_template(alt, ctx, a.get("tpl_res") or res)
        sc = a.get("min_score", 0.75)
        xy = " XY" if a.get("exact") else ""
        if a.get("off"):
            ox_, oy_ = S(a["x"] + a["off"][0], a["y"] + a["off"][1])
            if (ox_ - x, oy_ - y) != (0, 0):
                xy += f" OFF={ox_ - x},{oy_ - y}"
        if a.get("color"):
            xy += f" COL={a['color']},{int(a.get('ctol', 30))}"
        if a.get("still"):
            xy += " STILL"
        if a.get("edge"):
            xy += " EDGE"
        if a.get("lead") and t in ("tap_if", "wait_tap_if"):
            xy += f" LEAD={int(a['lead'])}"
        if a.get("scale"):
            xy += f" SCALE={float(a['scale'][0]):g}-{float(a['scale'][1]):g}"
        if int(a.get("confirm", 1) or 1) > 1:
            xy += f" CONFIRM={int(a['confirm'])}"
        if a.get("gone") and t in ("tap_if", "wait_tap_if"):
            xy += f" GONE={float(a['gone']):g}"
        if a.get("fallback") and t in ("tap_if", "wait_tap_if"):
            xy += " FB"
        ctx["needs"].add("TAP_IF / WAIT_TAP_IF / IF_IMG_AT (toolclick v2.5 trở lên)")
        if t == "tap_if":
            return [f"TAP_IF {tpl} {x} {y} {r} {sc}{xy}"]
        if t == "wait_tap_if":
            line = f"WAIT_TAP_IF {tpl} {x} {y} {float(a.get('timeout', 10)):g} {r} {sc}{xy}"
            if a.get("fail"):
                line += f" {script_ref(a['fail'], ctx, True)}"
            return [line]
        line = f"IF_IMG_AT {tpl} {x} {y} {r} {sc}{xy} {script_ref(a.get('then', ''), ctx, True)}"
        if a.get("else"):
            line += f" {script_ref(a['else'], ctx, True)}"
        return [line]
    if t == "wait_still":
        x, y = S(a["x"], a["y"])
        ratio = (tgt[0] / float(res[0])) if (res and tgt and res[0]) else 1.0
        r = int(round(float(a.get("radius", 0)) * ratio))
        return [f"WAIT_STILL {x} {y} {r} {float(a.get('timeout', 5)):g} {float(a.get('thr', 0.1)):g}"]
    if t == "tap_motion":
        x, y = S(a["x"], a["y"])
        ratio = (tgt[0] / float(res[0])) if (res and tgt and res[0]) else 1.0
        r = max(10, int(round(float(a.get("radius", 200)) * ratio)))
        area = max(10, int(round(float(a.get("area", 150)) * ratio * ratio)))
        line = f"TAP_MOTION {x} {y} {r} {float(a.get('timeout', 5)):g} {area}"
        if a.get("lead"):
            line += f" LEAD={int(a['lead'])}"
        if a.get("fallback"):
            line += " FB"
        if a.get("fail"):
            line += f" {script_ref(a['fail'], ctx, True)}"
        return [line]
    if t == "tap_color":
        x, y = S(a["x"], a["y"])
        to = float(a.get("timeout", 0) or 0)
        if to > 0:
            line = f"WAIT_TAP_COLOR {x} {y} {a.get('color', '000000')} {int(a.get('tol', 30))} {to:g}"
        else:
            line = f"TAP_COLOR {x} {y} {a.get('color', '000000')} {int(a.get('tol', 30))}"
        if a.get("fallback"):
            line += " FB"
        if to > 0 and a.get("fail"):
            line += f" {script_ref(a['fail'], ctx, True)}"
        return [line]
    if t in ("state_max", "state_watch"):
        ctx["needs"].add("STATE_MAX / STATE_WATCH (toolclick bản mới)")
        if t == "state_watch":
            return [f"STATE_WATCH {float(a.get('sec', 3)):g}"]
        nm = a.get("name") if a.get("name") in ("?", "*") else screen_name(a.get("name"))
        return [f"STATE_MAX {nm} {float(a.get('sec', 300)):g}"]
    if t == "on_fail":
        ctx["needs"].add("ON_FAIL (toolclick bản mới)")
        return [f"ON_FAIL {script_ref(a.get('fail', ''), ctx, True)} {int(a.get('times', 3))}"]
    if t in ("tap_colors", "if_colors", "screen_def", "wait_screen", "screen_switch", "app", "pinch"):
        ctx["needs"].add("TAP_COLORS / IF_COLORS / SCREEN_* / APP_* / PINCH (toolclick bản mới)")
        ratio = (tgt[0] / float(res[0])) if (res and tgt and res[0]) else 1.0
        pts = " ".join(f"{px},{py},{str(p[2]).upper()}" for p, (px, py) in
                       ((p, S(p[0], p[1])) for p in a.get("points") or []))
        if t == "tap_colors":
            x, y = S(a["x"], a["y"])
            to = float(a.get("timeout", 0) or 0)
            line = (f"WAIT_TAP_COLORS {x} {y} {int(a.get('tol', 30))} {to:g} {pts}" if to > 0
                    else f"TAP_COLORS {x} {y} {int(a.get('tol', 30))} {pts}")
            if a.get("fallback"):
                line += " FB"
            if int(a.get("confirm", 1) or 1) > 1:
                line += f" CONFIRM={int(a['confirm'])}"
            if a.get("gone"):
                line += f" GONE={float(a['gone']):g}"
            if to > 0 and a.get("fail"):
                line += f" {script_ref(a['fail'], ctx, True)}"
            return [line]
        if t == "if_colors":
            line = f"IF_COLORS {int(a.get('tol', 30))} {pts} {script_ref(a.get('then'), ctx, True) or '-'}"
            if a.get("else"):
                line += f" {script_ref(a['else'], ctx, True)}"
            return [line]
        if t == "screen_def":
            nm = screen_name(a.get("name"))
            if a.get("path"):
                x, y = S(a["x"], a["y"])
                r = max(5, int(round(float(a.get("radius", 60)) * ratio)))
                tpl = copy_template(a["path"], ctx, a.get("tpl_res") or res)
                return [f"SCREEN_DEF {nm} IMG {tpl} {x} {y} {r} {a.get('min_score', 0.8)}"
                        + (" EDGE" if a.get("edge") else "")]
            return [f"SCREEN_DEF {nm} {int(a.get('tol', 30))} {pts}"]
        if t == "wait_screen":
            line = f"WAIT_SCREEN {screen_name(a.get('name'))} {float(a.get('timeout', 10)):g}"
            if a.get("fail"):
                line += f" {script_ref(a['fail'], ctx, True)}"
            return [line]
        if t == "screen_switch":
            parts_ = [f"{screen_name(k)}={script_ref(v, ctx, True)}" for k, v in (a.get("map") or []) if v]
            if a.get("else"):
                parts_.append(f"ELSE={script_ref(a['else'], ctx, True)}")
            return [f"SCREEN_SWITCH {float(a.get('timeout', 10)):g} " + " ".join(parts_)]
        if t == "app":
            op = a.get("op", "APP_START")
            if op in ("APP_RESTART", "ENSURE_APP"):
                return [f"{op} {a.get('pkg', '')} {float(a.get('wait', 8)):g}"]
            return [f"{op} {a.get('pkg', '')}"]
        x, y = S(a["x"], a["y"])                        # pinch
        return [f"PINCH {x} {y} {int(round(a.get('d1', 200) * ratio))} {int(round(a.get('d2', 600) * ratio))} "
                f"{int(a.get('ms', 500))} {int(a.get('angle', 0))}"]
    if t == "pixel_if":
        ctx["needs"].add("PIXEL_IF")
        x, y = S(a["x"], a["y"])
        line = f"PIXEL_IF {x} {y} {a.get('color', '000000')} {a.get('tol', 20)} {script_ref(a.get('then', ''), ctx, True)}"
        if a.get("else"):
            line += f" {script_ref(a['else'], ctx, True)}"
        return [line]
    if t == "loop":
        if ctx.get("unroll"):
            return []
        ctx["needs"].add("LOOP/END_LOOP")
        return [f"LOOP {a.get('count', 1)}"]
    if t == "end_loop":
        return [] if ctx.get("unroll") else ["END_LOOP"]
    if t == "label":
        ctx["needs"].add("LABEL/GOTO")
        return [f"LABEL {a.get('label', 'L1')}"]
    if t == "goto":
        ctx["needs"].add("LABEL/GOTO")
        return [f"GOTO {a.get('label', 'L1')} {a.get('count', 1)}"]
    if t == "note":
        return [f"# {a.get('text', '')}"]
    if t == "raw":
        return [a.get("line", "")]
    return []


def build_export_lines(actions, ctx):
    """
    ctx: out_dir, target (W,H)|None, screen (W,H), serial, random_tap, touch_area,
         unroll (trải LOOP), meta (ghi '#@acts' để mở lại chính xác), native_long
    """
    ctx.setdefault("warnings", [])
    ctx.setdefault("needs", set())
    W, H = ctx.get("target") or ctx.get("screen") or (1080, 1920)
    out = [
        "# Auto-generated by ADB Coordinate Recorder v2",
        f"# Screen: {W}x{H}",
        f"# Device: {ctx.get('serial') or 'unknown'}",
    ]
    if ctx.get("meta"):
        out.append("#@ Dòng '#@acts' giúp Recorder mở lại script chính xác (toolclick coi là comment)")
    out.append("")
    i = 0
    while i < len(actions):
        a = actions[i]
        if a.get("type") == "loop" and ctx.get("unroll"):
            j = match_end(actions, i)
            group = actions[i:j + 1]
            body = []
            for b in expand_loops(group):
                body += action_lines(b, ctx)
            i = j + 1
        else:
            group = [a]
            body = action_lines(a, ctx)
            i += 1
        if ctx.get("meta"):
            out.append(f"{META_PREFIX}{len(body)} {json.dumps(group, ensure_ascii=False)}")
        out.extend(body)
    return out


def pick_stable_box(frames, x, y, box, sw, sh, reach=None):
    """Tìm ô ảnh mẫu ĐỨNG YÊN gần điểm chạm, dựa trên vài khung hình liên tiếp trước lúc chạm.
    Trả về (độ động tại điểm chạm, (dx, dy, độ động ô chọn) hoặc None). Độ động: 0 = đứng yên."""
    from PIL import ImageChops, ImageStat
    if len(frames) < 2:
        return None
    q = 4
    size = (max(1, sw // q), max(1, sh // q))
    small = [f.convert("L").resize(size) for f in frames]
    motion = ImageChops.difference(small[0], small[1])
    for i in range(1, len(small) - 1):
        motion = ImageChops.lighter(motion, ImageChops.difference(small[i], small[i + 1]))
    gray = small[-1]
    b = max(8, box // q)
    hb = b // 2
    r_ = max(2 * box, 200) if reach is None else reach
    R = max(b, r_ // q)
    cx0, cy0 = x // q, y // q
    step = max(2, b // 4)

    def stats(cx, cy):
        bx = (cx - hb, cy - hb, cx - hb + b, cy - hb + b)
        if bx[0] < 0 or bx[1] < 0 or bx[2] > size[0] or bx[3] > size[1]:
            return None
        return ImageStat.Stat(motion.crop(bx)).mean[0], ImageStat.Stat(gray.crop(bx)).stddev[0]

    here = stats(cx0, cy0)
    best = None
    for dy in range(-R, R + 1, step):
        for dx in range(-R, R + 1, step):
            if dx * dx + dy * dy > R * R:
                continue
            st = stats(cx0 + dx, cy0 + dy)
            if not st or st[1] < 12:              # vùng trơn (1 màu) không làm ảnh mẫu được
                continue
            d = (dx * dx + dy * dy) ** 0.5
            cost = st[0] * 4 + d * 0.15           # ưu tiên đứng yên, rồi tới gần điểm chạm
            if best is None or cost < best[0]:
                best = (cost, dx * q, dy * q, st[0])
    return (here[0] if here else 99.0), (best[1:] if best else None)


def describe_action(a):
    t = a.get("type")
    b = os.path.basename
    if t in AT_TYPES:
        s = (f"{t.upper()} {b(a.get('path', ''))} @({a.get('x')},{a.get('y')}) "
             f"r{a.get('radius', 60)} ≥{a.get('min_score', 0.75)}")
        if t == "wait_tap_if":
            s += f" ⏱{float(a.get('timeout', 10)):g}s" + (f" | không thấy → {b(a['fail'])}" if a.get("fail") else "")
        if t == "if_img_at":
            s += f" → {b(a.get('then', ''))}" + (f" | ELSE → {b(a['else'])}" if a.get("else") else "")
        if a.get("off"):
            s += f" ⊕ảnh lệch {a['off'][0]},{a['off'][1]}"
        if a.get("alts"):
            s += f" +{len(a['alts'])} ảnh"
        if a.get("path") and os.path.isfile(mask_path(a["path"])):
            s += " 🎭"
        if a.get("color"):
            s += f" 🎨#{a['color']}±{a.get('ctol', 30)}"
        if a.get("still"):
            s += " ⏸đứng yên"
        if a.get("edge"):
            s += " ✏viền"
        if a.get("scale"):
            s += f" ↔{float(a['scale'][0]):g}-{float(a['scale'][1]):g}"
        if int(a.get("confirm", 1) or 1) > 1:
            s += f" ✔{a['confirm']}khung"
        if a.get("gone"):
            s += f" 👻mất≤{float(a['gone']):g}s"
        if a.get("lead"):
            s += f" 🏃đón {a['lead']}ms"
        if a.get("fallback"):
            s += " ↪không thấy vẫn bấm"
        return s + (" XY" if a.get("exact") else "")
    if t == "tap":
        return f"TAP {a.get('x')} {a.get('y')}"
    if t == "swipe":
        k = "CURVE" if a.get("curve") else "SWIPE"
        return f"{k} {a.get('x1')},{a.get('y1')} → {a.get('x2')},{a.get('y2')} ({a.get('dur', 400)}ms)"
    if t == "long_press":
        return f"LONG_PRESS {a.get('x')} {a.get('y')} ({a.get('ms', 800)}ms)"
    if t == "sleep":
        return f"SLEEP {a.get('ms')}ms" + (f"  (thật {a['rec_ms']}ms)" if a.get("rec_ms") else "")
    if t == "note":
        return f"# {a.get('text', '')}"
    if t == "wait_r":
        return f"WAIT_R_S {a.get('min')} {a.get('max')}"
    if t == "key":
        return f"KEY {a.get('key')}"
    if t == "notify_after":
        return f"NOTIFY_AFTER {a.get('time', '')} {a.get('msg', '')[:20]}"
    if t == "tap_random":
        return f"TAP_RANDOM ({len(a.get('points', []))} điểm)"
    if t == "find_tap":
        return f"FIND_TAP {b(a.get('path', ''))} ≥{a.get('min_score', 0.65)}"
    if t == "wait_tap":
        to = a.get("timeout", 0) or 0
        return f"WAIT_TAP {b(a.get('path', ''))} ({'∞' if to <= 0 else str(to) + 's'})"
    if t == "find_include":
        s = f"FIND_INCLUDE {b(a.get('path', ''))} → {b(a.get('success', ''))}"
        return s + (f" | không thấy → {b(a['fail'])}" if a.get("fail") else "")
    if t == "watch_tap":
        return f"WATCH_TAP {b(a.get('path', ''))}"
    if t == "include":
        return f"INCLUDE {b(a.get('path', ''))}"
    if t == "if_img":
        s = f"IF {b(a.get('path', ''))} → {b(a.get('then', ''))}"
        return s + (f" | ELSE → {b(a['else'])}" if a.get("else") else "")
    if t == "text":
        return f"TEXT {a.get('text', '')[:30]}"
    if t == "wait_still":
        r = int(a.get("radius", 0) or 0)
        where = "cả màn hình" if r <= 0 else f"quanh ({a.get('x')},{a.get('y')}) r{r}"
        return f"WAIT_STILL {where} ≤{float(a.get('timeout', 5)):g}s"
    if t == "tap_motion":
        s = f"TAP_MOTION quanh ({a.get('x')},{a.get('y')}) r{a.get('radius', 200)} ⏱{float(a.get('timeout', 5)):g}s"
        if a.get("lead"):
            s += f" 🏃đón {a['lead']}ms"
        if a.get("fallback"):
            s += " ↪không thấy vẫn bấm"
        return s
    if t == "tap_color":
        to = float(a.get("timeout", 0) or 0)
        s = (f"{'WAIT_TAP_COLOR' if to > 0 else 'TAP_COLOR'} ({a.get('x')},{a.get('y')}) "
             f"#{a.get('color')} ±{a.get('tol', 30)}" + (f" ⏱{to:g}s" if to > 0 else ""))
        if a.get("fallback"):
            s += " ↪sai màu vẫn bấm"
        if a.get("fail"):
            s += f" | sai màu → {b(a['fail'])}"
        return s
    if t == "tap_colors":
        to = float(a.get("timeout", 0) or 0)
        s = (f"{'WAIT_TAP_COLORS' if to > 0 else 'TAP_COLORS'} {len(a.get('points') or [])} điểm màu ±{a.get('tol', 30)} "
             f"→ bấm ({a.get('x')},{a.get('y')})" + (f" ⏱{to:g}s" if to > 0 else ""))
        if a.get("fallback"):
            s += " ↪sai màu vẫn bấm"
        if int(a.get("confirm", 1) or 1) > 1:
            s += f" ✔{a['confirm']}khung"
        if a.get("gone"):
            s += f" 👻mất≤{float(a['gone']):g}s"
        if a.get("fail"):
            s += f" | sai → {b(a['fail'])}"
        return s
    if t == "state_max":
        nm = {"?": "màn hình lạ (?)", "*": "mọi màn hình khác (*)"}.get(a.get("name"), f"«{a.get('name')}»")
        return f"⏰ STATE_MAX ở {nm} quá {float(a.get('sec', 300)):g}s = KẸT → phục hồi"
    if t == "state_watch":
        return f"⏰ STATE_WATCH tự dò màn hình mỗi {float(a.get('sec', 3)):g}s"
    if t == "on_fail":
        return f"🛟 ON_FAIL lỗi → chạy {b(a.get('fail', ''))} rồi chạy lại từ đầu (tối đa {int(a.get('times', 3))} lần liền)"
    if t == "if_colors":
        return (f"IF_COLORS {len(a.get('points') or [])} điểm màu ±{a.get('tol', 30)} → {b(a.get('then') or '') or '-'}"
                + (f" | ELSE → {b(a['else'])}" if a.get("else") else ""))
    if t == "screen_def":
        if a.get("path"):
            return (f"SCREEN_DEF «{screen_name(a.get('name'))}» ảnh {b(a['path'])} @({a.get('x')},{a.get('y')})"
                    + (" ✏viền" if a.get("edge") else ""))
        return f"SCREEN_DEF «{screen_name(a.get('name'))}» {len(a.get('points') or [])} điểm màu ±{a.get('tol', 30)}"
    if t == "wait_screen":
        return (f"WAIT_SCREEN «{screen_name(a.get('name'))}» ⏱{float(a.get('timeout', 10)):g}s"
                + (f" | không thấy → {b(a['fail'])}" if a.get("fail") else " | không thấy → DỪNG"))
    if t == "screen_switch":
        mp = ", ".join(f"{screen_name(k)}→{b(v)}" for k, v in (a.get("map") or []) if v)
        return f"SCREEN_SWITCH ⏱{float(a.get('timeout', 10)):g}s {mp}" + (f" | ELSE → {b(a['else'])}" if a.get("else") else "")
    if t == "app":
        op = a.get("op", "APP_START")
        return f"{op} {a.get('pkg', '')}" + (f" (chờ {float(a.get('wait', 8)):g}s)" if op in ("APP_RESTART", "ENSURE_APP") else "")
    if t == "pinch":
        d1, d2 = a.get("d1", 200), a.get("d2", 600)
        return (f"PINCH ({a.get('x')},{a.get('y')}) {d1}→{d2}px {a.get('ms', 500)}ms "
                + ("phóng to" if d2 > d1 else "thu nhỏ") + (f" góc {a.get('angle')}" if a.get("angle") else ""))
    if t == "pixel_if":
        s = f"PIXEL_IF ({a.get('x')},{a.get('y')}) #{a.get('color')} ±{a.get('tol')} → {b(a.get('then', ''))}"
        return s + (f" | ELSE → {b(a['else'])}" if a.get("else") else "")
    if t == "loop":
        return f"LOOP ×{a.get('count', 1)}"
    if t == "end_loop":
        return "END_LOOP"
    if t == "label":
        return f"LABEL {a.get('label')}"
    if t == "goto":
        c = a.get("count", 1)
        return f"GOTO {a.get('label')} (×{'∞' if not c or c <= 0 else c})"
    if t == "raw":
        return f"? {a.get('line', '')}"
    return str(t)


# =====================================================================
# Ứng dụng
# =====================================================================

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
              "Có COL: thấy ảnh HOẶC (x, y) đúng màu là bấm. 🎭 = có mặt nạ bỏ phần động; '+N ảnh' = nhiều trạng thái.\n"
              "STILL (⏸): chờ đứng yên rồi mới tìm. LEAD=ms (🏃): vật đang chạy → bấm đón đầu.\n"
              "EDGE (✏): ảnh thường không khớp thì thử tiếp theo ĐƯỜNG VIỀN (bỏ qua màu/độ sáng) → nút đổi màu, nhấp nháy, phát sáng vẫn nhận ra.\n"
              "SCALE=0.85-1.15 (↔): nút phóng to / thu nhỏ (nhịp đập) → thử ảnh mẫu nhiều cỡ (chậm hơn 2–3 lần, chỉ bật cho nút cần).\n"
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



# Chú thích nút / ô chọn trên thanh công cụ (rê chuột vào là hiện)
BTN_HELP = {
    "Refresh": "Tải lại danh sách máy đang cắm (adb devices).",
    "Restart ADB": "Khởi động lại kết nối ADB khi máy bị mất / không nhận.",
    "Đặt tên máy": "Đặt tên dễ nhớ cho máy đang chọn (te1, te2...).",
    "Chụp màn hình": "Chụp màn hình máy đang chọn để lấy toạ độ / cắt ảnh mẫu.",
    "📐 Kiểm tra độ phân giải": "So độ phân giải của máy đang chọn: máy thật / Coord / script xuất / ToolClick / PhoneWall có trùng nhau không.\n"
                               "Khác nhau là nguyên nhân hay gặp nhất của bấm lệch.",
    "🔧 Đồng bộ máy": "So TẤT CẢ máy với 1 máy mẫu: độ phân giải, DPI, cỡ chữ, thanh điều hướng, hiệu ứng, xoay.\n"
                     "Bấm ✅ Đồng bộ để đặt các máy lệch giống máy mẫu → script làm trên 1 máy chạy đúng trên máy khác.\n"
                     "📸 Đo lệch giao diện: để mọi máy cùng 1 màn hình game → biết máy nào giao diện bị dời (thanh điều hướng, toàn màn hình...).",
    "TAP": "Chế độ TAP: click lên ảnh → thêm lệnh chạm tại điểm đó.",
    "SWIPE (kéo)": "Chế độ SWIPE: kéo chuột trên ảnh → thêm lệnh vuốt từ điểm đầu tới điểm cuối.",
    "NHẤN GIỮ": "Chế độ NHẤN GIỮ: click lên ảnh → thêm lệnh nhấn giữ (LONG_PRESS).",
    "MÀU (pixel)": "Chế độ MÀU: click lên ảnh → lấy màu điểm đó (PIXEL_IF: đúng màu thì chạy script).\n⚠ ToolClick chưa hỗ trợ PIXEL_IF.",
    "VẬT ĐỘNG → bấm": "Chế độ VẬT ĐỘNG → bấm: click giữa vùng vật hay chạy qua → lệnh TAP_MOTION: thấy vật chuyển động trong vùng là bấm vào nó,\n"
                      "có bấm đón đầu (vật chạy tới đâu sau N ms).",
    "🎨 Nhiều điểm màu": "Click 3–5 điểm đặc trưng lên ảnh → TAP_COLORS / WAIT_TAP_COLORS / IF_COLORS.\n"
                        "Mọi điểm đúng màu mới bấm / rẽ nhánh: chắc hơn 1 điểm màu, nhanh hơn dò ảnh nhiều (hợp chạy 40 máy).",
    "🖥 Dấu hiệu màn hình": "SCREEN_DEF: đặt tên 1 màn hình (sảnh, trận, popup...) + vài điểm màu nhận ra nó. Không bấm gì;\n"
                           "dùng cho '⏳ Chờ màn hình' và '🔀 Theo màn hình'. Nên để ở đầu script.",
    "⏳ Chờ màn hình": "WAIT_SCREEN: chờ tới khi máy ở đúng màn hình đã đặt tên (hết giờ → chạy file lỗi hoặc DỪNG).",
    "🔀 Theo màn hình": "SCREEN_SWITCH: nhận ra máy đang ở màn hình nào → chạy đúng script của màn đó;\n"
                       "không nhận ra → chạy ELSE (vd BACK / đóng popup) để tự phục hồi.",
    "📱 App / Link": "Mở / tắt / mở lại game, 'bị văng thì mở lại' (ENSURE_APP), hoặc mở 1 đường link. Không cần chạm.",
    "⏰ Giới hạn màn hình": "STATE_MAX / STATE_WATCH: ở 1 màn hình quá lâu (popup lạ, lặp mà không lỗi) = KẸT → chạy 🛟 ON_FAIL\n"
                          "rồi chạy lại từ đầu. Mỗi màn hình 1 giới hạn riêng (trận dài, sảnh ngắn); '?' = màn hình lạ.",
    "🛟 Khi lỗi → chạy": "ON_FAIL: khi 1 lệnh làm script DỪNG (chờ ảnh / màn hình quá giờ...) → chạy script phục hồi\n"
                        "(vd BACK, đóng popup, APP_RESTART) rồi chạy lại TỪ ĐẦU; lỗi liền N lần mới dừng hẳn. Không bao giờ kẹt vòng.",
    "📸 Ảnh động": "BẬT: mỗi lần cắt / lấy lại ảnh mẫu, Coord quay thêm 12 khung THẬT của ô đó (ảnh trên Coord chỉ là 1 khung tĩnh).\n"
                  "Nút động → lấy khung chuẩn nhất + ảnh khung khác + mặt nạ bỏ glow + SCALE + XY + CONFIRM=2.",
    "📸 Nút động": "Chọn dòng ảnh của nút động rồi bấm: quay 12 khung → tự thêm ảnh khung (a|b|c), mặt nạ bỏ glow,\n"
                  "đo phóng to/thu nhỏ (SCALE), nút động tại chỗ thì bật XY + CONFIRM=2. Máy phải đang ở cảnh có nút.",
    "🤏 2 ngón (PINCH)": "Chạm 2 ngón để phóng to / thu nhỏ (bản đồ...). Có nút '▶ Thử ngay trên máy'.",
    "⏸ Chờ đứng yên": "Thêm WAIT_STILL: chờ màn hình hết chuyển động (chuyển cảnh, hiệu ứng) rồi mới chạy tiếp — thay SLEEP đoán mò.",
    "MÀU → bấm": "Chế độ MÀU → bấm: click vào giữa nút → lệnh chờ điểm đó đúng màu rồi mới bấm (TAP_COLOR / WAIT_TAP_COLOR).\n"
                 "Nhanh, không cần ảnh mẫu, ít bị ảnh động xung quanh làm sai.",
    "CHỌN điểm (kéo khung)": "Kéo 1 khung trên ảnh → chọn các lệnh có toạ độ nằm trong khung.",
    "Hủy (Esc)": "Huỷ thao tác đang làm (cắt ảnh, chọn điểm...).",
    "🖱 Click ảnh = bấm thật trên máy": "Bật: click / kéo trên ảnh = bấm / vuốt THẬT trên máy (điều khiển từ xa).\nKết hợp ▶ Ghi để vừa bấm vừa ghi lệnh.",
    "▶ Ghi": "Bắt đầu GHI: mọi lần bấm / vuốt (trên máy, trên PhoneWall hoặc trên ảnh) đều thành lệnh, tự chèn SLEEP theo thời gian chờ thật.",
    "❚❚": "Tạm dừng ghi (bấm lại ▶ Ghi để ghi tiếp).",
    "■": "Dừng ghi.",
    "📷 Kèm ảnh": "Bật: mỗi TAP khi ghi sẽ kèm ảnh mẫu quanh chỗ bấm (TAP_IF / WAIT_TAP_IF) → chạy chỉ bấm khi thấy đúng nút.\nTắt: chỉ ghi toạ độ (nhanh, ổn định với game có ảnh động).",
    "🎨 Kèm màu": "Bật: lệnh ảnh khi ghi lưu thêm MÀU tại điểm chạm → khi chạy thấy ảnh HOẶC đúng màu là bấm (ít trượt hơn).\n"
                 "Chỗ chạm trơn (không có hình) sẽ thành lệnh MÀU → bấm.",
    "📷+ Ảnh cho TAP vừa ghi": "Đang ghi không kèm ảnh → gắn ảnh mẫu cho lần TAP vừa ghi (dùng cho các nút quan trọng).",
    "📝 Ghi chú": "Thêm 1 dòng ghi chú (# ...) vào script, không chạy.",
    "SLEEP": "Thêm lệnh đợi (mili-giây). 1000 ms = 1 giây.",
    "WAIT random": "Thêm lệnh đợi ngẫu nhiên từ min tới max GIÂY (WAIT_R_S).",
    "KEY": "Thêm lệnh bấm phím Android (Back = 4, Home = 3, Enter = 66...).",
    "KEY ESC": "Thêm lệnh bấm phím ESC / Back.",
    "TEXT": "Thêm lệnh gõ chữ vào ô đang chọn trên máy.",
    "TAP thủ công": "Nhập tay toạ độ X, Y để thêm lệnh TAP.",
    "Hẹn Telegram": "Thêm lệnh hẹn giờ: sau khoảng thời gian đó sẽ báo về Telegram / điện thoại.",
    "Nhân bản": "Nhân bản các dòng đang chọn thêm N lần.",
    "🎲 Random SLEEP": "Làm SLEEP ngẫu nhiên (±%, +ms) hoặc chèn WAIT random dưới mỗi SLEEP cho giống người.",
    "✏ Sửa SLEEP hàng loạt": "Sửa nhiều SLEEP cùng lúc: đặt bằng / nhân / cộng / giới hạn; có thể chỉ sửa SLEEP đúng 1 giá trị.",
    "Cắt template": "Kéo khung trên ảnh để cắt ảnh mẫu (template) dùng cho các lệnh nhận diện ảnh.",
    "FIND_TAP": "Chọn ảnh mẫu → thêm lệnh: tìm ảnh trên cả màn hình, thấy thì bấm vào giữa ảnh.",
    "Đợi ảnh rồi click": "Chọn ảnh mẫu → thêm lệnh WAIT_TAP: chờ tới khi ảnh xuất hiện rồi bấm.",
    "WATCH click": "Chọn ảnh mẫu → canh nền: trước mỗi lệnh sau đó, hễ thấy ảnh này (vd nút X quảng cáo) là bấm.",
    "IF ảnh": "Thêm lệnh IF: thấy ảnh → chạy script A, không thấy → script B.",
    "Thấy ảnh → chạy": "Thấy ảnh → chạy 1 script .txt (không thấy → script khác, tuỳ chọn).",
    "🔍 Thử template": "Thử tìm ảnh mẫu trên màn hình máy đang chọn: xem có thấy không, độ khớp bao nhiêu.",
    "🔍 Thử trên TẤT CẢ máy": "Thử tìm ảnh mẫu trên tất cả máy đang cắm, để biết máy nào nhận ra / không.",
    "🧹 Kiểm tra script": "Soát lỗi từng bước của script (thiếu ảnh, sai thông số...) + tìm ảnh mẫu dư không script nào dùng.\nBấm đúp 1 dòng lỗi để nhảy tới bước đó.",
    "Bọc LOOP": "Bọc các dòng đang chọn trong vòng lặp N lần.",
    "LABEL": "Thêm nhãn (đánh dấu chỗ) để GOTO nhảy về.",
    "GOTO": "Thêm lệnh nhảy về 1 LABEL (N lần hoặc mãi mãi).",
    "Gọi script": "Thêm lệnh INCLUDE: chạy 1 file script .txt khác rồi quay lại.",
    "TAP random": "Gộp các TAP đang chọn thành 1 lệnh: mỗi lần chạy bấm ngẫu nhiên 1 trong các điểm.",
    "▶ Mục chọn": "Chạy thử trên máy các dòng đang chọn.",
    "▶ Từ dòng chọn": "Chạy thử trên máy từ dòng đang chọn tới hết.",
    "▶ Tất cả": "Chạy thử cả script trên máy đang chọn.",
    "▶ Nhiều máy...": "Chạy thử script trên nhiều máy cùng lúc.",
    "■ Dừng": "Dừng chạy thử.",
    "Lỗi → dừng": "Bật: lệnh nào lỗi (vd không thấy ảnh) thì dừng chạy thử ngay.",
    "⚡ Bấm nhanh": "Chạy thử: gửi TAP / SWIPE / nhấn giữ qua kết nối scrcpy (~0,05 giây) thay cho 'adb shell input' "
                   "(~0,4–0,8 giây/lần trên S9). Không có scrcpy thì tự dùng adb như cũ.\n"
                   "Nếu thấy bấm lệch thì tắt đi (adb input luôn đúng toạ độ).",
    "Xoá màu": "Xoá màu xanh / đỏ (đúng / lỗi) của lần chạy thử trước trong danh sách lệnh.",
    "👁 So máy khác": "Mở cửa sổ xem màn hình 1 máy khác để so với máy đang ghi.",
    "↶ Hoàn tác": "Huỷ thao tác vừa làm (Ctrl+Z).",
    "↷ Làm lại": "Làm lại thao tác vừa huỷ (Ctrl+Y).",
    "Xóa lọc": "Xoá ô tìm, hiện lại toàn bộ lệnh.",
    "Start": "Bấm giờ: bắt đầu đếm (để đo thời gian chờ cần cho SLEEP).",
    "Stop": "Bấm giờ: dừng đếm.",
    "Reset": "Bấm giờ: về 0.",
    "🔴 Xem trực tiếp, mỗi": "Tự chụp lại màn hình máy liên tục (xem gần như trực tiếp), mỗi N mili-giây.",
    "Hiện điểm đã ghi:": "Vẽ các điểm / đường vuốt đã ghi lên ảnh màn hình.",
    "▲ Lên": "Đưa dòng đang chọn lên trên 1 bậc.",
    "▼ Xuống": "Đưa dòng đang chọn xuống dưới 1 bậc.",
    "Chèn script": "Chèn toàn bộ lệnh của 1 file .txt khác vào dưới dòng đang chọn.",
    "Copy": "Copy các dòng đang chọn.",
    "Paste": "Dán các dòng đã copy vào dưới dòng đang chọn.",
    "Xóa tất cả": "Xoá hết lệnh trong danh sách (có thể Hoàn tác).",
    "Đặt tên": "Đặt tên riêng cho dòng đang chọn (dễ nhìn, không ảnh hưởng khi chạy).",
    "Sửa": "Sửa thông số dòng đang chọn (cũng có thể bấm đúp vào dòng).",
    "Xóa (Del)": "Xoá các dòng đang chọn.",
    "Tự đặt tên": "Tự đặt tên file script theo ngày giờ / nội dung.",
    "Xuất .txt (cho toolclick)": "Lưu script thành file .txt cho ToolClick chạy (ảnh mẫu được chép vào thư mục templates/ bên cạnh).",
    "Xuất nhanh → thư mục toolclick": "Xuất .txt thẳng vào thư mục script của ToolClick (không phải chọn chỗ lưu).",
    "Mở .txt để chỉnh": "Mở 1 file .txt đã xuất để sửa tiếp trong Coord.",
    "Mở script cũ → copy": "Mở script cũ ở cửa sổ riêng để chọn lệnh copy sang script đang làm.",
    "Mở JSON": "Mở file dự án JSON (lưu đầy đủ mọi thông tin của Coord).",
    "Lưu JSON": "Lưu dự án thành JSON để mở lại chính xác sau này.",
    "⚙ Tùy chọn ▾  (cuộn chuột để xem hết)": "Mở / đóng bảng tuỳ chọn xuất file và ghi.",
    "🔄 Tự cập nhật file .txt đã xuất mỗi khi sửa (toolclick luôn chạy bản mới)": "Bật: mỗi lần sửa trong Coord, file .txt đã xuất tự được ghi lại → ToolClick luôn chạy bản mới nhất.",
    "📷 Không thấy ảnh → vẫn bấm theo toạ độ (không dừng script)": "Bật: lệnh có ảnh mà không thấy ảnh thì vẫn bấm theo toạ độ đã ghi (FB) thay vì dừng script.",
    "Xuất TAP thành TAP_RANDOM_POINTS (5 điểm quanh)": "Bật: mỗi TAP xuất thành 5 điểm lệch vài px, mỗi lần chạy bấm 1 điểm (giống người).\nTắt: bấm đúng tuyệt đối toạ độ.",
    "SWIPE mới dùng SWIPE_CURVE (human-like)": "Bật: lệnh vuốt mới là vuốt cong giống tay người (đường đi hơi khác mỗi lần).",
    "Xuất LOOP dạng lệnh LOOP/END_LOOP (cần toolclick hỗ trợ)": "Tắt (nên tắt): Coord tự trải LOOP thành các lệnh lặp lại → ToolClick chạy được.\nBật: giữ lệnh LOOP/END_LOOP (ToolClick chưa hiểu).",
    "Xuất nhấn giữ dạng LONG_PRESS (cần toolclick hỗ trợ)": "Bật: nhấn giữ xuất thành LONG_PRESS. Tắt: xuất thành SWIPE tại chỗ (cũng là nhấn giữ).",
    "Lưu thông tin để mở lại chính xác (#@acts)": "Bật: ghi thêm dòng ẩn '#@acts' vào .txt để mở lại trong Coord y nguyên (ToolClick coi là ghi chú).",
    "Chạy thử / So máy: áp dụng hiệu chỉnh 📐 của toolclick": "Bật: khi chạy thử trong Coord cũng cộng khoản bù 'hiệu chỉnh dòng máy' của ToolClick.\nMáy đã đồng bộ độ phân giải thì nên tắt.",
    "Lấy từ máy": "Điền độ phân giải đang đặt của máy đang chọn vào ô 'Xuất theo độ phân giải'.",
    "FHD+ đồng bộ": "Điền 1080x2220: xuất script theo độ phân giải này (toạ độ + ảnh mẫu tự quy đổi).",
}


class WidgetTip:
    """Rê chuột vào nút → hiện chú thích sau 0.5 giây."""

    def __init__(self, w, text, delay=500):
        self.w, self.text, self.delay = w, text, delay
        self.tip = self.job = None
        w.bind("<Enter>", self._enter, add="+")
        w.bind("<Leave>", self._hide, add="+")
        w.bind("<ButtonPress>", self._hide, add="+")

    def _enter(self, e):
        self._hide()
        self.job = self.w.after(self.delay, self._show)

    def _show(self):
        self.job = None
        x = self.w.winfo_rootx() + 10
        y = self.w.winfo_rooty() + self.w.winfo_height() + 4
        self.tip = tw = tk.Toplevel(self.w)
        tw.wm_overrideredirect(True)
        try:
            tw.attributes("-topmost", True)
        except Exception:
            pass
        tk.Label(tw, text=self.text, justify="left", bg="#ffffe0", relief="solid", bd=1,
                 font=("Segoe UI", 9), wraplength=420, padx=6, pady=3).pack()
        tw.wm_geometry(f"+{x}+{y}")

    def _hide(self, e=None):
        if self.job:
            try:
                self.w.after_cancel(self.job)
            except Exception:
                pass
            self.job = None
        if self.tip:
            try:
                self.tip.destroy()
            except Exception:
                pass
            self.tip = None


def attach_button_tips(root, table=BTN_HELP):
    """Gắn chú thích cho mọi nút / ô chọn có chữ trùng trong bảng."""
    n = 0
    stack = [root]
    while stack:
        w = stack.pop()
        stack.extend(w.winfo_children())
        try:
            t = str(w.cget("text")).strip()
        except Exception:
            continue
        if t in table and w.winfo_class() in ("TButton", "TCheckbutton", "TRadiobutton", "Button",
                                                "Checkbutton", "Radiobutton"):
            WidgetTip(w, table[t])
            n += 1
    return n

def _alive(w):
    try:
        return bool(w.winfo_exists())
    except Exception:
        return False


class CompareWindow(tk.Toplevel):
    """👁 Màn hình 1 máy khác + các điểm TAP / SWIPE của script vẽ đúng chỗ toolclick sẽ bấm trên máy đó."""

    def __init__(self, app, serial):
        super().__init__(app)
        self.app = app
        self.serial = serial
        self.img = None
        self.photo = None
        self.scale = 1.0
        self.ox = self.oy = 0
        self._job = None
        self._busy = False
        self.geometry("520x940")
        top = ttk.Frame(self)
        top.pack(fill="x", padx=6, pady=4)
        devs, nums = app._all_devices()
        self._labels = {app._dev_label(s, nums): s for s in devs}
        self.dev_var = tk.StringVar()
        self.cb = ttk.Combobox(top, textvariable=self.dev_var, values=list(self._labels), state="readonly", width=48)
        self.cb.pack(side="left")
        self.cb.bind("<<ComboboxSelected>>", lambda e: self.set_device(self._labels.get(self.dev_var.get())))
        self.live = tk.BooleanVar(value=True)
        ttk.Checkbutton(top, text="Trực tiếp", variable=self.live, command=self._tick).pack(side="left", padx=6)
        self.info = tk.StringVar(value="")
        ttk.Label(self, textvariable=self.info, foreground="gray", wraplength=500).pack(anchor="w", padx=6)
        self.canvas = tk.Canvas(self, bg="#222", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Configure>", lambda e: self.redraw())
        self.canvas.bind("<Motion>", self._motion)
        self.protocol("WM_DELETE_WINDOW", self._close)
        self.set_device(serial)

    def set_device(self, serial):
        if not serial:
            return
        self.serial = serial
        for l, s in self._labels.items():
            if s == serial:
                self.dev_var.set(l)
        self.title(f"👁 So máy: {get_nickname(serial) or serial}")
        self.img = None
        self.info.set("Đang chụp...")
        threading.Thread(target=lambda: device_model(serial), daemon=True).start()
        self._capture()
        self._tick()

    def _tick(self):
        if self._job:
            self.after_cancel(self._job)
            self._job = None
        if self.live.get() and _alive(self):
            self._capture()
            self._job = self.after(1500, self._tick)

    def _capture(self):
        if self._busy:
            return
        self._busy = True
        serial = self.serial

        def work():
            img = grab_screen(serial, fast=True, live=True)
            self.after(0, self._got, serial, img)
        threading.Thread(target=work, daemon=True).start()

    def _got(self, serial, img):
        self._busy = False
        if not _alive(self) or serial != self.serial:
            return
        if img is None:
            self.info.set("Không chụp được màn hình máy này.")
            return
        if self.img is not None and same_image(self.img, img):
            return
        self.img = img
        self.redraw()

    def redraw(self):
        c = self.canvas
        c.delete("all")
        if self.img is None:
            return
        cw, ch = c.winfo_width(), c.winfo_height()
        if cw < 50 or ch < 50:
            return
        iw, ih = self.img.size
        self.scale = min(cw / iw, ch / ih, 1.0)
        nw, nh = max(1, int(iw * self.scale)), max(1, int(ih * self.scale))
        self.ox, self.oy = (cw - nw) // 2, (ch - nh) // 2
        self.photo = ImageTk.PhotoImage(self.img.resize((nw, nh), RS_LANCZOS))
        c.create_image(self.ox, self.oy, anchor="nw", image=self.photo)
        screen = (iw, ih)
        calib = bool(self.app.calib_var.get())
        serial = self.serial

        def P(a, x, y):
            dx, dy = to_device(a, x, y, screen, serial, calib)
            return self.ox + dx * self.scale, self.oy + dy * self.scale

        self.app._draw_markers(c, P)
        cal = calib_for(serial) if calib else None
        model = _MODEL.get(serial, "")
        self.info.set(f"{iw}x{ih}" + (f" · {model}" if model else "") +
                      (" · có hiệu chỉnh 📐" if cal else " · không hiệu chỉnh") +
                      " — điểm vẽ ĐÚNG chỗ toolclick sẽ bấm trên máy này. Chọn dòng lệnh bên Coord để tô đỏ.")

    def _motion(self, e):
        if self.img is None:
            return
        x, y = int((e.x - self.ox) / self.scale), int((e.y - self.oy) / self.scale)
        if 0 <= x < self.img.size[0] and 0 <= y < self.img.size[1]:
            self.title(f"👁 {get_nickname(self.serial) or self.serial}  —  X:{x} Y:{y}")

    def _close(self):
        if self._job:
            self.after_cancel(self._job)
        self.app._compare = None
        self.destroy()


class RecorderApp(tk.Tk):
    _pick_cb = None          # đang chọn điểm cho hộp thoại (nhiều điểm màu / tâm PINCH): hàm nhận (x, y)

    def __init__(self):
        super().__init__()
        self.title(f"ADB Coordinate Recorder {APP_VERSION} - Tìm tọa độ cho toolclick")
        self.geometry("1440x940")
        self.minsize(1150, 720)

        self.serial = None
        self.screen_w = 1080
        self.screen_h = 1920
        self.original_img = None
        self.photo = None
        self.scale = 1.0
        self.offset_x = 0
        self.offset_y = 0

        # Mỗi action là 1 dict, ví dụ:
        # {"type": "tap", "x", "y", "res": [W, H], "note", "name"}
        # {"type": "swipe", "x1", "y1", "x2", "y2", "dur", "curve"}
        # {"type": "long_press", "x", "y", "ms"}   {"type": "pixel_if", "x", "y", "color", "tol", "then", "else"}
        # {"type": "loop", "count"} / {"type": "end_loop"} / {"type": "label", "label"} / {"type": "goto", "label", "count"}
        self.actions = []
        self._view_map = []  # vị trí trong listbox → vị trí trong self.actions
        self._serial_map = {}

        self.mode = tk.StringVar(value="tap")  # tap | swipe | long | pixel | crop
        self.swipe_start = None
        self.temp_line = None
        self.crop_start = None
        self.crop_rect = None
        self.templates_dir = TEMPLATES_DIR
        self.clipboard = []
        self.current_file = None

        # Undo / Redo
        self._history = [json.dumps([])]
        self._hist_pos = 0
        self._suppress_hist = False

        # Ghi chạm
        self._recording = False
        self._rec_paused = False
        self._rec_proc = None
        self._run_marks = {}        # dòng → "run" / "done" / "err" / "warn" (tô màu khi chạy thử)
        self._test_err = None

        # Chạy thử
        self._tls = threading.local()
        self._calib_on = True
        self._multi_threads = []
        self._compare = None
        self._test_thread = None
        self._test_stop = threading.Event()

        # Khung hình gần nhất (chỉ giữ khi đang ghi) -> lấy ảnh TRƯỚC lúc chạm
        self._frames = collections.deque(maxlen=8)
        self._rec_n = 0

        # Chụp màn hình / hiển thị
        self._capturing = False
        self._redisplay_job = None
        self._auto_job = None
        self._last_hover = 0.0
        self._mag_photo = None

        # Kéo-thả trong danh sách
        self._drag_from = None
        self._drag_moved = False

        self._last_autosave_key = None

        self._build_menu()
        self._build_ui()
        self.protocol("WM_DELETE_WINDOW", self.on_close)
        self._cap_cost = 0.0
        self._cap_src = ""
        init_scrcpy()
        self.refresh_devices()
        if not SCRCPY_OK:
            self.after(2500, lambda: self.info_label.config(
                text=f"Xem trực tiếp dùng chụp màn hình (chậm ~0.5-1 giây) vì {SCRCPY_WHY}. "
                     "Chép scrcpy_link.py + scrcpy-server từ toolclick sang cạnh Coord để nhanh như View Phone."))
        self.after(700, self._offer_restore)
        self.after(1500, self._toggle_auto)  # bật xem trực tiếp sẵn
        self.after(10000, self._autosave_tick)

    # ------------------------------------------------------------------
    # Giao diện
    # ------------------------------------------------------------------
    def _build_menu(self):
        mb = tk.Menu(self)
        fm = tk.Menu(mb, tearoff=0)
        fm.add_command(label="Mở .txt để chỉnh...", command=self.open_txt_edit)
        self.recent_menu = tk.Menu(fm, tearoff=0)
        fm.add_cascade(label="Mở gần đây", menu=self.recent_menu)
        fm.add_command(label="Mở script cũ → copy lệnh...", command=self.open_old_to_copy)
        fm.add_separator()
        fm.add_command(label="Mở JSON...", command=self.load_json)
        fm.add_command(label="Lưu JSON...", command=self.save_json)
        fm.add_separator()
        fm.add_command(label="Xuất .txt...", command=self.export_txt)
        fm.add_command(label="Xuất nhanh → thư mục toolclick", command=self.quick_export)
        fm.add_separator()
        fm.add_command(label="Thoát", command=self.on_close)
        mb.add_cascade(label="Tệp", menu=fm)

        em = tk.Menu(mb, tearoff=0)
        em.add_command(label="Hoàn tác", accelerator="Ctrl+Z", command=self.undo)
        em.add_command(label="Làm lại", accelerator="Ctrl+Y", command=self.redo)
        em.add_separator()
        em.add_command(label="Copy", accelerator="Ctrl+C", command=self.copy_selected)
        em.add_command(label="Paste", accelerator="Ctrl+V", command=self.paste_actions)
        em.add_command(label="Xóa", accelerator="Del", command=self.delete_selected)
        em.add_separator()
        em.add_command(label="Đổi tọa độ → độ phân giải máy hiện tại", command=self.convert_to_current_res)
        mb.add_cascade(label="Sửa", menu=em)
        self.config(menu=mb)
        self._rebuild_recent_menu()

    def _flow(self, frame):
        """Hàng nút tự xuống dòng khi cửa sổ hẹp (không bị che mất nút ở bên phải)."""
        kids = frame.pack_slaves()
        infos = []
        for k in kids:
            info = dict(k.pack_info())
            info.pop("in", None)
            infos.append(info)
            k.pack_forget()
        st = {"w": 0, "lines": []}

        def reflow():
            w = frame.winfo_width()
            if w <= 1 or w == st["w"]:
                return
            st["w"] = w
            for k in kids:
                k.pack_forget()
            for ln in st["lines"]:
                ln.destroy()
            st["lines"] = []
            line, x = None, 0
            for k, info in zip(kids, infos):
                px = info.get("padx", 0)
                px = sum(px) if isinstance(px, (tuple, list)) else 2 * int(px or 0)
                kw = k.winfo_reqwidth() + px
                if line is None or (x + kw > w and x > 0):
                    line = ttk.Frame(frame)
                    line.pack(fill="x", anchor="w")
                    st["lines"].append(line)
                    x = 0
                k.pack(in_=line, **info)
                k.lift()                       # nằm trên khung hàng mới tạo (không bị che)
                x += kw

        frame.bind("<Configure>", lambda e: frame.after_idle(reflow), add="+")
        frame.after_idle(reflow)

    def _build_ui(self):
        # ===== Hàng 1: Device + Mode + Ghi chạm =====
        row1 = ttk.Frame(self)
        row1.pack(fill="x", padx=8, pady=4)

        ttk.Label(row1, text="Device:").pack(side="left")
        self.device_var = tk.StringVar()
        self.device_combo = ttk.Combobox(row1, textvariable=self.device_var, width=26, state="readonly")
        self.device_combo.pack(side="left", padx=4)
        self.device_combo.bind("<<ComboboxSelected>>", self.on_device_select)
        ttk.Button(row1, text="Refresh", command=self.refresh_devices).pack(side="left", padx=2)
        ttk.Button(row1, text="Restart ADB", command=self.restart_adb).pack(side="left", padx=2)
        ttk.Button(row1, text="Đặt tên máy", command=self.rename_device).pack(side="left", padx=4)
        ttk.Button(row1, text="Chụp màn hình", command=self.capture_screen).pack(side="left", padx=6)
        ttk.Button(row1, text="📐 Kiểm tra độ phân giải", command=self.check_resolution).pack(side="left", padx=2)
        ttk.Button(row1, text="🔧 Đồng bộ máy", command=self.sync_devices_ui).pack(side="left", padx=2)

        ttk.Separator(row1, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Label(row1, text="Mode:").pack(side="left")
        for text, val in (("TAP", "tap"), ("SWIPE (kéo)", "swipe"), ("NHẤN GIỮ", "long"), ("MÀU (pixel)", "pixel"), ("MÀU → bấm", "colortap"), ("VẬT ĐỘNG → bấm", "motion"),
                          ("CHỌN điểm (kéo khung)", "select")):
            ttk.Radiobutton(row1, text=text, variable=self.mode, value=val,
                            command=self._on_mode_change).pack(side="left", padx=3)
        ttk.Button(row1, text="Hủy (Esc)", command=self.cancel_mode).pack(side="left", padx=4)
        self.control_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(row1, text="🖱 Click ảnh = bấm thật trên máy", variable=self.control_var,
                        command=self._on_control_toggle).pack(side="left", padx=4)

        ttk.Separator(row1, orient="vertical").pack(side="left", fill="y", padx=8)
        ttk.Label(row1, text="Ghi chạm:").pack(side="left")
        ttk.Button(row1, text="▶ Ghi", width=6, command=self.start_touch_record).pack(side="left", padx=2)
        ttk.Button(row1, text="❚❚", width=4, command=self.pause_touch_record).pack(side="left", padx=2)
        ttk.Button(row1, text="■", width=4, command=self.stop_touch_record).pack(side="left", padx=2)
        self.rec_img_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(row1, text="📷 Kèm ảnh", variable=self.rec_img_var,
                        command=self._on_rec_img_toggle).pack(side="left", padx=2)
        self.rec_col_var = tk.BooleanVar(value=load_config().get("rec_color", True))

        def _save_col():
            c_ = load_config()
            c_["rec_color"] = self.rec_col_var.get()
            save_config(c_)
        ttk.Checkbutton(row1, text="🎨 Kèm màu", variable=self.rec_col_var, command=_save_col).pack(side="left", padx=2)
        self.anim_auto_var = tk.BooleanVar(value=load_config().get("anim_auto", True))

        def _save_anim():
            c_ = load_config()
            c_["anim_auto"] = self.anim_auto_var.get()
            save_config(c_)
        ttk.Checkbutton(row1, text="📸 Ảnh động", variable=self.anim_auto_var, command=_save_anim).pack(side="left", padx=2)
        ttk.Button(row1, text="📷+ Ảnh cho TAP vừa ghi", command=self.image_for_last_tap).pack(side="left", padx=2)
        ttk.Button(row1, text="📝 Ghi chú", command=self.add_note).pack(side="left", padx=4)

        # ===== Hàng 2 =====
        row2 = ttk.Frame(self)
        row2.pack(fill="x", padx=8, pady=1)
        basic = ttk.LabelFrame(row2, text="Cơ bản")
        basic.pack(side="left", padx=4, pady=2)
        for text, cmd in (("SLEEP", self.add_sleep), ("WAIT random", self.add_wait_r), ("KEY", self.add_key),
                          ("KEY ESC", self.add_key_esc), ("TEXT", self.add_sample_text),
                          ("TAP thủ công", self.add_tap_manual), ("Hẹn Telegram", self.add_notify_after),
                          ("Nhân bản", self.repeat_selected), ("🎲 Random SLEEP", self.randomize_sleeps),
                          ("✏ Sửa SLEEP hàng loạt", self.bulk_edit_sleeps),
                          ("⏸ Chờ đứng yên", self.add_wait_still)):
            ttk.Button(basic, text=text, command=cmd).pack(side="left", padx=2, pady=2)

        img = ttk.LabelFrame(row2, text="Nhận diện ảnh")
        img.pack(side="left", padx=4, pady=2)
        for text, cmd in (("Cắt template", self.start_crop_template), ("FIND_TAP", self.add_find_tap_from_file),
                          ("Đợi ảnh rồi click", self.add_wait_tap), ("WATCH click", self.add_watch_tap),
                          ("IF ảnh", self.add_if), ("Thấy ảnh → chạy", self.add_image_trigger),
                          ("🔍 Thử template", self.test_template),
                          ("🔍 Thử trên TẤT CẢ máy", self.test_template_all),
                          ("🧹 Kiểm tra script", self.check_script)):
            ttk.Button(img, text=text, command=cmd).pack(side="left", padx=2, pady=2)

        # ===== Hàng 3 =====
        row3 = ttk.Frame(self)
        row3.pack(fill="x", padx=8, pady=1)
        flow = ttk.LabelFrame(row3, text="Luồng / Script")
        flow.pack(side="left", padx=4, pady=2)
        for text, cmd in (("Bọc LOOP", self.wrap_loop), ("LABEL", self.add_label), ("GOTO", self.add_goto),
                          ("Gọi script", self.add_include), ("TAP random", self.create_random_tap_group)):
            ttk.Button(flow, text=text, command=cmd).pack(side="left", padx=2, pady=2)

        test = ttk.LabelFrame(row3, text="Chạy thử trên máy")
        test.pack(side="left", padx=4, pady=2)
        ttk.Button(test, text="▶ Mục chọn", command=self.test_selected).pack(side="left", padx=2, pady=2)
        ttk.Button(test, text="▶ Từ dòng chọn", command=self.test_from_selected).pack(side="left", padx=2, pady=2)
        ttk.Button(test, text="▶ Tất cả", command=self.test_all).pack(side="left", padx=2, pady=2)
        ttk.Button(test, text="▶ Nhiều máy...", command=self.test_multi).pack(side="left", padx=2, pady=2)
        ttk.Button(test, text="■ Dừng", command=self.stop_test).pack(side="left", padx=2, pady=2)
        self.stop_on_err_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(test, text="Lỗi → dừng", variable=self.stop_on_err_var).pack(side="left", padx=2)
        self.fast_tap_var = tk.BooleanVar(value=bool(load_config().get("fast_tap", False)))
        self._fast_tap = self.fast_tap_var.get()

        def _on_fast(*_):
            self._fast_tap = self.fast_tap_var.get()
            c_ = load_config()
            c_["fast_tap"] = self._fast_tap
            save_config(c_)
        self.fast_tap_var.trace_add("write", _on_fast)
        ttk.Checkbutton(test, text="⚡ Bấm nhanh", variable=self.fast_tap_var).pack(side="left", padx=2)
        ttk.Button(test, text="Xoá màu", command=self.clear_run_marks).pack(side="left", padx=2, pady=2)
        ttk.Button(test, text="👁 So máy khác", command=self.open_compare).pack(side="left", padx=6, pady=2)

        adv = ttk.LabelFrame(row3, text="Nâng cao")
        adv.pack(side="left", padx=4, pady=2)
        for text, cmd in (("🎨 Nhiều điểm màu", self.add_colors_cmd), ("🖥 Dấu hiệu màn hình", self.add_screen_def),
                          ("⏳ Chờ màn hình", self.add_wait_screen), ("🔀 Theo màn hình", self.add_screen_switch),
                          ("📱 App / Link", self.add_app_cmd), ("🤏 2 ngón (PINCH)", self.add_pinch),
                          ("🛟 Khi lỗi → chạy", self.add_on_fail), ("⏰ Giới hạn màn hình", self.add_state_max),
                          ("📸 Nút động", self.capture_frames_selected)):
            ttk.Button(adv, text=text, command=cmd).pack(side="left", padx=2, pady=2)

        hist = ttk.LabelFrame(row3, text="Lịch sử")
        hist.pack(side="left", padx=4, pady=2)
        ttk.Button(hist, text="↶ Hoàn tác", command=self.undo).pack(side="left", padx=2, pady=2)
        ttk.Button(hist, text="↷ Làm lại", command=self.redo).pack(side="left", padx=2, pady=2)

        for r_ in (row1, row2, row3):
            self._flow(r_)
        self.after(300, lambda: attach_button_tips(self))   # rê chuột vào nút → chú thích (đợi dựng xong UI)

        # ===== Vùng chính =====
        main = ttk.PanedWindow(self, orient="horizontal")
        main.pack(fill="both", expand=True, padx=6, pady=4)

        # --- Trái: ảnh màn hình ---
        left = ttk.Frame(main)
        main.add(left, weight=3)

        self.canvas = tk.Canvas(left, bg="#222", highlightthickness=0, cursor="crosshair")
        self.canvas.pack(fill="both", expand=True)
        self.canvas.bind("<Button-1>", self.on_canvas_click)
        self.canvas.bind("<B1-Motion>", self.on_canvas_drag)
        self.canvas.bind("<ButtonRelease-1>", self.on_canvas_release)
        self.canvas.bind("<Motion>", self.on_canvas_motion)
        self.canvas.bind("<Leave>", lambda e: self.hover_var.set("Rê chuột lên ảnh để xem tọa độ & màu"))
        self.canvas.bind("<Configure>", lambda e: self._schedule_redisplay())
        self.canvas.create_text(400, 200, text="Chọn device → màn hình sẽ tự chụp\nHoặc bấm «Chụp màn hình»",
                                fill="#888", font=("Segoe UI", 12), tags="hint")

        bottom = ttk.Frame(left)
        bottom.pack(fill="x", pady=2)
        self.mag_canvas = tk.Canvas(bottom, width=126, height=126, bg="#111", highlightthickness=1,
                                    highlightbackground="#555")
        self.mag_canvas.pack(side="left", padx=(0, 6))

        info_col = ttk.Frame(bottom)
        info_col.pack(side="left", fill="both", expand=True)

        hover_row = ttk.Frame(info_col)
        hover_row.pack(fill="x")
        self.swatch = tk.Label(hover_row, width=3, bg="#222", relief="solid", bd=1)
        self.swatch.pack(side="left", padx=(0, 6))
        self.hover_var = tk.StringVar(value="Rê chuột lên ảnh để xem tọa độ & màu")
        ttk.Label(hover_row, textvariable=self.hover_var, font=("Consolas", 10)).pack(side="left")

        self.info_label = ttk.Label(info_col, text="Chọn device → Chụp màn hình → Click/Kéo trên ảnh để lấy tọa độ",
                                    wraplength=760)
        self.info_label.pack(fill="x", pady=3)

        tool_row = ttk.Frame(info_col)
        tool_row.pack(fill="x", pady=2)
        self.timer_var = tk.StringVar(value="00:00.0")
        ttk.Label(tool_row, textvariable=self.timer_var, font=("Consolas", 14, "bold"),
                  foreground="#2980b9").pack(side="left", padx=4)
        ttk.Button(tool_row, text="Start", width=6, command=self._timer_start).pack(side="left", padx=2)
        ttk.Button(tool_row, text="Stop", width=6, command=self._timer_stop).pack(side="left", padx=2)
        ttk.Button(tool_row, text="Reset", width=6, command=self._timer_reset).pack(side="left", padx=2)
        self._timer_running = False
        self._timer_start_ts = 0
        self._timer_elapsed = 0.0

        ttk.Separator(tool_row, orient="vertical").pack(side="left", fill="y", padx=8)
        self.auto_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(tool_row, text="🔴 Xem trực tiếp, mỗi", variable=self.auto_var,
                        command=self._toggle_auto).pack(side="left")
        self.auto_iv_var = tk.StringVar(value="0.7")
        ttk.Entry(tool_row, textvariable=self.auto_iv_var, width=4).pack(side="left", padx=2)
        ttk.Label(tool_row, text="giây").pack(side="left")
        self.show_markers_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(tool_row, text="Hiện điểm đã ghi:", variable=self.show_markers_var,
                        command=self._redraw_markers).pack(side="left", padx=(10, 2))
        # Kiểu hiện: tất cả / chỉ bước đang chọn / vài bước mới ghi → bớt rối khi script dài, nhiều màn hình
        self.marker_mode_var = tk.StringVar(value=load_config().get("marker_mode", MARKER_MODES[2]))
        mm = ttk.Combobox(tool_row, textvariable=self.marker_mode_var, values=MARKER_MODES,
                          width=20, state="readonly")
        mm.pack(side="left")

        def _on_marker_mode(_e=None):
            cfg = load_config()
            cfg["marker_mode"] = self.marker_mode_var.get()
            save_config(cfg)
            self._redraw_markers()
            if getattr(self, "_redraw_preview", None):
                try:
                    self._redraw_preview()
                except Exception:
                    pass
        mm.bind("<<ComboboxSelected>>", _on_marker_mode)

        # --- Phải: danh sách lệnh ---
        right = ttk.Frame(main)
        main.add(right, weight=1)

        head = ttk.Frame(right)
        head.pack(fill="x", padx=4, pady=2)
        ttk.Label(head, text="Danh sách lệnh:").pack(side="left")
        self.count_var = tk.StringVar(value="0 lệnh")
        ttk.Label(head, textvariable=self.count_var, foreground="gray").pack(side="right")

        search_fr = ttk.Frame(right)
        search_fr.pack(fill="x", padx=4, pady=2)
        ttk.Label(search_fr, text="Tìm:").pack(side="left")
        self.search_var = tk.StringVar()
        self.search_var.trace_add("write", lambda *a: self._refresh_list())
        ttk.Entry(search_fr, textvariable=self.search_var, width=24).pack(side="left", padx=4)
        ttk.Button(search_fr, text="Xóa lọc", command=lambda: self.search_var.set("")).pack(side="left")

        list_frame = ttk.Frame(right)
        list_frame.pack(fill="both", expand=True, padx=4)
        self.actions_list = tk.Listbox(list_frame, font=("Consolas", 10), selectmode="extended", height=4,
                                       activestyle="none", exportselection=False)   # height nhỏ: màn thấp vẫn thấy phần dưới
        scrollbar = ttk.Scrollbar(list_frame, orient="vertical", command=self.actions_list.yview)
        self.actions_list.configure(yscrollcommand=scrollbar.set)
        self.actions_list.pack(side="left", fill="both", expand=True)
        scrollbar.pack(side="right", fill="y")

        lb = self.actions_list
        lb.bind("<Delete>", lambda e: self.delete_selected())
        ListHoverTip(lb, get_text=self._hover_help)   # rê chuột vào lệnh → chú thích lệnh đó
        lb.bind("<BackSpace>", lambda e: self.delete_selected())
        lb.bind("<Double-Button-1>", lambda e: self.edit_selected())
        lb.bind("<F2>", lambda e: self.rename_selected())
        for ks in ("<Control-a>", "<Control-A>"):
            lb.bind(ks, lambda e: (lb.selection_set(0, "end"), self._redraw_markers(), "break")[-1])
        lb.bind("<Button-3>", self._show_context_menu)
        lb.bind("<<ListboxSelect>>", lambda e: (self._redraw_markers(),
                                                self._autosave_soon(),
                                                self._compare is not None and self._compare.winfo_exists()
                                                and self._compare.redraw()))
        lb.bind("<ButtonPress-1>", self._drag_press)
        lb.bind("<B1-Motion>", self._drag_motion)
        lb.bind("<ButtonRelease-1>", self._drag_release)

        # Phím tắt toàn cửa sổ (bỏ qua khi đang gõ trong ô nhập)
        for seq in ("<Control-z>", "<Control-Z>"):
            self._shortcut(seq, self.undo)
        for seq in ("<Control-y>", "<Control-Y>"):
            self._shortcut(seq, self.redo)
        for seq in ("<Control-c>", "<Control-C>"):
            self._shortcut(seq, lambda: self.copy_selected(silent=True))
        for seq in ("<Control-v>", "<Control-V>"):
            self._shortcut(seq, lambda: self.paste_actions(silent=True))
        self._shortcut("<Escape>", self.cancel_mode)

        # Menu chuột phải
        self.ctx_menu = tk.Menu(self, tearoff=0)
        self.ctx_menu.add_command(label="▶ Chạy thử dòng này", command=self.test_selected)
        self.ctx_menu.add_command(label="▶▶ Chạy từ dòng này đến hết", command=self.test_from_selected)
        self.ctx_menu.add_command(label="🔁 Đổi vuốt (SWIPE/CURVE) → TAP", command=self.swipe_to_tap)
        self.ctx_menu.add_command(label="🎲 Random thời gian SLEEP (các dòng đang chọn)", command=self.randomize_sleeps)
        self.ctx_menu.add_command(label="✏ Sửa SLEEP hàng loạt (các dòng đang chọn)", command=self.bulk_edit_sleeps)
        self.ctx_menu.add_command(label="⏱ Trả SLEEP về thời gian chờ thật lúc ghi", command=self.restore_real_sleeps)
        self.ctx_menu.add_command(label="🖼 Xem ảnh mẫu của dòng này", command=self.view_template)
        self.ctx_menu.add_command(label="↪ Không thấy ảnh vẫn bấm toạ độ: BẬT / TẮT (các dòng đang chọn)",
                                  command=self.toggle_fallback)
        self.ctx_menu.add_command(label="🎯 Bỏ ảnh / màu → chỉ TAP toạ độ (dòng đang chọn, không chọn = cả script)",
                                  command=self.image_to_tap)
        self.ctx_menu.add_command(label="📷 Thêm / lấy lại ảnh mẫu tại điểm này (từ màn hình đang hiện)",
                                  command=self.recapture_template)
        self.ctx_menu.add_command(label="🎨 Đổi thành MÀU → bấm (lấy màu tại điểm này, từ màn hình đang hiện)",
                                  command=self.tap_to_color_selected)
        self.ctx_menu.add_command(label="🎨 Ảnh HOẶC màu: thêm / bỏ màu cho lệnh ảnh đang chọn (từ màn hình đang hiện)",
                                  command=self.toggle_color_on_images)
        self.ctx_menu.add_command(label="🎭 Tạo mặt nạ bỏ phần hình động (quay máy 2 giây — máy phải đang ở cảnh có nút)",
                                  command=self.make_mask_selected)
        self.ctx_menu.add_command(label="📸 Chụp nhiều khung nút động → tự thêm ảnh khung + mặt nạ + SCALE (máy phải đang ở cảnh có nút)",
                                  command=self.capture_frames_selected)
        self.ctx_menu.add_command(label="↔ Nút phóng to / thu nhỏ: đặt SCALE (thử ảnh mẫu nhiều cỡ)…",
                                  command=self.set_scale_selected)
        self.ctx_menu.add_command(label="➕ Thêm ảnh trạng thái khác của nút (từ màn hình đang hiện)",
                                  command=self.add_alt_state_selected)
        self.ctx_menu.add_command(label="⏸ Chờ đứng yên rồi mới tìm ảnh: BẬT / TẮT (các dòng đang chọn)",
                                  command=self.toggle_still_selected)
        self.ctx_menu.add_command(label="🏃 Vật đang chạy → bấm đón đầu: BẬT / TẮT (các dòng đang chọn)",
                                  command=self.toggle_lead_selected)
        self.ctx_menu.add_command(label="✏ So theo đường viền (nút đổi màu / nhấp nháy / phát sáng): BẬT / TẮT",
                                  command=self.toggle_edge_selected)
        self.ctx_menu.add_command(label="✔ Phải thấy vài khung liên tiếp mới bấm (CONFIRM)…",
                                  command=self.set_confirm_selected)
        self.ctx_menu.add_command(label="👻 Bấm xong kiểm tra nút đã biến mất (GONE)…",
                                  command=self.set_gone_selected)
        self.ctx_menu.add_command(label="🖥 Dùng ảnh của lệnh này làm dấu hiệu màn hình (SCREEN_DEF)",
                                  command=self.screen_def_from_image)
        self.ctx_menu.add_command(label="🔍 Thử template", command=self.test_template)
        self.ctx_menu.add_command(label="🔍 Thử template trên TẤT CẢ máy", command=self.test_template_all)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Chèn script vào đây", command=self.insert_script_at)
        self.ctx_menu.add_command(label="Bọc LOOP", command=self.wrap_loop)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Copy (Ctrl+C)", command=self.copy_selected)
        self.ctx_menu.add_command(label="Paste (Ctrl+V)", command=self.paste_actions)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Sửa (Double-click)", command=self.edit_selected)
        self.ctx_menu.add_command(label="Ghi chú...", command=self.edit_note)
        self.ctx_menu.add_command(label="Đặt tên (F2)", command=self.rename_selected)
        self.ctx_menu.add_separator()
        self.ctx_menu.add_command(label="Xóa (Del)", command=self.delete_selected)

        btn_frame = ttk.Frame(right)
        btn_frame.pack(fill="x", padx=4, pady=4)
        buttons = (("Xóa (Del)", self.delete_selected), ("Sửa", self.edit_selected),
                   ("Đặt tên", self.rename_selected), ("Xóa tất cả", self.clear_all),
                   ("Copy", self.copy_selected), ("Paste", self.paste_actions),
                   ("Chèn script", self.insert_script_at), ("▲ Lên", lambda: self.move_item(-1)),
                   ("▼ Xuống", lambda: self.move_item(1)))
        for k, (text, cmd) in enumerate(buttons):
            ttk.Button(btn_frame, text=text, command=cmd).grid(row=k // 5, column=k % 5, padx=1, pady=1, sticky="ew")
        for c in range(5):
            btn_frame.columnconfigure(c, weight=1)
        ttk.Label(right, text="Mẹo: kéo-thả dòng để sắp xếp lại", foreground="gray").pack(anchor="w", padx=6)

        export_frame = ttk.Frame(right)
        export_frame.pack(fill="x", padx=4, pady=4)
        name_fr = ttk.Frame(export_frame)
        name_fr.pack(fill="x", pady=2)
        ttk.Label(name_fr, text="Tên script:").pack(side="left")
        self.script_name_var = tk.StringVar(value="")
        ttk.Entry(name_fr, textvariable=self.script_name_var, width=22).pack(side="left", padx=4)
        ttk.Button(name_fr, text="Tự đặt tên", command=self.auto_name_script).pack(side="left")

        ttk.Button(export_frame, text="Xuất .txt (cho toolclick)", command=self.export_txt).pack(fill="x", pady=1)
        ttk.Button(export_frame, text="Xuất nhanh → thư mục toolclick", command=self.quick_export).pack(fill="x", pady=1)
        self.auto_sync_var = tk.BooleanVar(value=load_config().get("auto_sync", True))

        def _save_auto_sync():
            c = load_config()
            c["auto_sync"] = self.auto_sync_var.get()
            save_config(c)
            if self.auto_sync_var.get():
                self._schedule_auto_sync()
        ttk.Checkbutton(export_frame, text="🔄 Tự cập nhật file .txt đã xuất mỗi khi sửa (toolclick luôn chạy bản mới)",
                        variable=self.auto_sync_var, command=_save_auto_sync).pack(anchor="w")
        two = ttk.Frame(export_frame)
        two.pack(fill="x", pady=1)
        ttk.Button(two, text="Mở .txt để chỉnh", command=self.open_txt_edit).pack(side="left", fill="x", expand=True)
        ttk.Button(two, text="Mở script cũ → copy", command=self.open_old_to_copy).pack(side="left", fill="x", expand=True)
        three = ttk.Frame(export_frame)
        three.pack(fill="x", pady=1)
        ttk.Button(three, text="Lưu JSON", command=self.save_json).pack(side="left", fill="x", expand=True)
        ttk.Button(three, text="Mở JSON", command=self.load_json).pack(side="left", fill="x", expand=True)

        # Tùy chọn: khung cuộn được (màn hình thấp vẫn thấy hết), bấm tiêu đề để ẩn/hiện
        opt_head = ttk.Frame(right)
        opt_head.pack(fill="x", padx=4, pady=(4, 0))
        opt_wrap = ttk.Frame(right)
        opt_cv = tk.Canvas(opt_wrap, highlightthickness=0, height=180)
        opt_sb = ttk.Scrollbar(opt_wrap, orient="vertical", command=opt_cv.yview)
        opt_cv.configure(yscrollcommand=opt_sb.set)
        opt_sb.pack(side="right", fill="y")
        opt_cv.pack(side="left", fill="both", expand=True)
        opt = ttk.LabelFrame(opt_cv, text="Tùy chọn")
        opt_win = opt_cv.create_window((0, 0), window=opt, anchor="nw")

        def _opt_fit(e=None):
            opt_cv.configure(scrollregion=opt_cv.bbox("all"))
            want = min(opt.winfo_reqheight(), max(100, min(220, int(self.winfo_height() * 0.2))))
            if abs(int(opt_cv.cget("height")) - want) > 4:
                opt_cv.configure(height=want)
        opt.bind("<Configure>", _opt_fit)
        opt_cv.bind("<Configure>", lambda e: (opt_cv.itemconfigure(opt_win, width=e.width), _opt_fit()))

        def _opt_wheel(e):
            if getattr(e, "num", None) == 4:
                opt_cv.yview_scroll(-3, "units")
            elif getattr(e, "num", None) == 5:
                opt_cv.yview_scroll(3, "units")
            else:
                opt_cv.yview_scroll(int(-e.delta / 40) or (-1 if e.delta > 0 else 1), "units")
            return "break"

        def _opt_enter(e):
            for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.bind_all(ev, _opt_wheel)

        def _opt_leave(e):
            for ev in ("<MouseWheel>", "<Button-4>", "<Button-5>"):
                self.unbind_all(ev)
        opt_wrap.bind("<Enter>", _opt_enter)
        opt_wrap.bind("<Leave>", _opt_leave)

        cfg_o = load_config()
        self.opt_shown = tk.BooleanVar(value=cfg_o.get("opt_shown", True))

        def _opt_toggle(save=True):
            if self.opt_shown.get():
                opt_wrap.pack(fill="both", padx=4, pady=(0, 4), after=opt_head)
                opt_btn.config(text="⚙ Tùy chọn ▾  (cuộn chuột để xem hết)")
            else:
                opt_wrap.pack_forget()
                opt_btn.config(text="⚙ Tùy chọn ▸  (bấm để mở)")
            if save:
                c = load_config()
                c["opt_shown"] = self.opt_shown.get()
                save_config(c)
        opt_btn = ttk.Button(opt_head, command=lambda: (self.opt_shown.set(not self.opt_shown.get()), _opt_toggle()))
        opt_btn.pack(fill="x")
        _opt_toggle(save=False)
        self.use_curve_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="SWIPE mới dùng SWIPE_CURVE (human-like)", variable=self.use_curve_var).pack(anchor="w")
        self.use_random_tap_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="Xuất TAP thành TAP_RANDOM_POINTS (5 điểm quanh)",
                        variable=self.use_random_tap_var).pack(anchor="w")

        grid = ttk.Frame(opt)
        grid.pack(fill="x", pady=2)
        self.touch_area_var = tk.StringVar(value="8")
        self.swipe_dur_var = tk.StringVar(value="400")
        self.long_ms_var = tk.StringVar(value="800")
        self.rec_box_var = tk.StringVar(value="120")
        self.rec_wait_var = tk.StringVar(value="10")
        self.rec_cap_var = tk.StringVar(value=str(load_config().get("rec_cap", 0)))   # 0 = giữ thời gian chờ thật
        for r, (lbl, var) in enumerate((("Vùng chạm random (px):", self.touch_area_var),
                                         ("Thời gian swipe mặc định (ms):", self.swipe_dur_var),
                                         ("Nhấn giữ mặc định (ms):", self.long_ms_var),
                                         ("📷 Ghi kèm ảnh: cỡ ảnh mẫu (px):", self.rec_box_var),
                                         ("📷 Chờ ảnh tối đa (giây):", self.rec_wait_var),
                                         ("📷 Rút SLEEP trước lệnh ảnh còn (ms, 0=giữ):", self.rec_cap_var))):
            ttk.Label(grid, text=lbl).grid(row=r, column=0, sticky="w")
            ttk.Entry(grid, textvariable=var, width=7).grid(row=r, column=1, sticky="w", padx=4)

        def _save_cap(*_):
            c_ = load_config()
            c_["rec_cap"] = self._int(self.rec_cap_var, 0)
            save_config(c_)
        self.rec_cap_var.trace_add("write", _save_cap)

        kind_fr = ttk.Frame(opt)
        kind_fr.pack(fill="x", pady=2)
        ttk.Label(kind_fr, text="📷 Ghi chạm kèm ảnh thành:").pack(side="left")
        self.rec_kind_var = tk.StringVar(value="WAIT_TAP_IF")
        ttk.Combobox(kind_fr, textvariable=self.rec_kind_var, values=["WAIT_TAP_IF", "TAP_IF"], width=13,
                     state="readonly").pack(side="left", padx=4)
        self.rec_fb_var = tk.BooleanVar(value=load_config().get("rec_fallback", True))

        def _save_fb():
            c = load_config()
            c["rec_fallback"] = self.rec_fb_var.get()
            save_config(c)
        ttk.Checkbutton(opt, text="📷 Không thấy ảnh → vẫn bấm theo toạ độ (không dừng script)",
                        variable=self.rec_fb_var, command=_save_fb).pack(anchor="w")

        res_fr = ttk.Frame(opt)
        res_fr.pack(fill="x", pady=2)
        ttk.Label(res_fr, text="Xuất theo độ phân giải:").pack(side="left")
        self.target_res_var = tk.StringVar(value="")
        ttk.Entry(res_fr, textvariable=self.target_res_var, width=11).pack(side="left", padx=3)
        ttk.Button(res_fr, text="Lấy từ máy", command=self._fill_target_res).pack(side="left")
        ttk.Button(res_fr, text="FHD+ đồng bộ", command=lambda: self.target_res_var.set("1080x2220")).pack(side="left", padx=2)
        ttk.Label(opt, text="(VD 1080x2220 — để trống = giữ nguyên. Đổi độ phân giải thì ảnh mẫu FIND cũng được thu/phóng theo)",
                  foreground="gray", wraplength=330).pack(anchor="w")

        self.native_loop_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt, text="Xuất LOOP dạng lệnh LOOP/END_LOOP (cần toolclick hỗ trợ)",
                        variable=self.native_loop_var).pack(anchor="w")
        self.native_long_var = tk.BooleanVar(value=False)
        ttk.Checkbutton(opt, text="Xuất nhấn giữ dạng LONG_PRESS (cần toolclick hỗ trợ)",
                        variable=self.native_long_var).pack(anchor="w")
        self.calib_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="Chạy thử / So máy: áp dụng hiệu chỉnh 📐 của toolclick",
                        variable=self.calib_var).pack(anchor="w")
        self.meta_var = tk.BooleanVar(value=True)
        ttk.Checkbutton(opt, text="Lưu thông tin để mở lại chính xác (#@acts)",
                        variable=self.meta_var).pack(anchor="w")

    def _shortcut(self, seq, fn):
        def handler(e):
            w = self.focus_get()
            if isinstance(w, (tk.Entry, tk.Text, tk.Spinbox)):
                return None
            fn()
            return "break"
        self.bind(seq, handler)

    def _on_control_toggle(self):
        if self.control_var.get():
            self.info_label.config(text="Click / kéo trên ảnh = bấm / vuốt THẬT trên máy (ảnh tự cập nhật). "
                                        "Bấm ▶ Ghi để vừa bấm vừa ghi lệnh; không Ghi thì chỉ điều khiển.")
        else:
            self.info_label.config(text="Click trên ảnh = chỉ thêm lệnh (không bấm trên máy).")

    def _device_input(self, *args):
        """Gửi lệnh input lên máy đang chọn (luồng phụ), rồi chụp lại màn hình sớm."""
        serial = self.serial
        if not serial:
            return

        def work():
            link = scrcpy_link(serial, 1.0)
            done = False
            if link is not None:
                try:
                    op = args[0]
                    if op == "tap":
                        done = bool(link.tap(float(args[1]), float(args[2])))
                    elif op == "swipe" and (args[1], args[2]) == (args[3], args[4]):
                        done = bool(link.tap(float(args[1]), float(args[2]), hold=int(args[5]) / 1000.0))
                    elif op == "swipe":
                        done = bool(link.swipe(float(args[1]), float(args[2]), float(args[3]), float(args[4]), int(args[5])))
                except Exception:
                    done = False
            if not done:
                adb(serial, "shell", "input", *[str(a) for a in args], timeout=15)
            time.sleep(0.15 if done else 0.35)
            self.after(0, lambda: self.capture_screen(silent=True))
        threading.Thread(target=work, daemon=True).start()

    def _frame_before(self, tp):
        """Khung hình của máy đang ghi, chụp TRƯỚC lúc chạm ít nhất 0.25 giây (để không dính hiệu ứng nút bị bấm)."""
        frames = [f for f in list(self._frames) if f[1] == self.serial]
        if not frames:
            return self.original_img
        if tp is None:
            tp = time.time()
        cand = [f for f in frames if f[0] <= tp - 0.25]
        return (cand[-1] if cand else frames[0])[2]

    def _tap_with_image(self, a, tp, kind, box):
        """1 cú TAP đã ghi → WAIT_TAP_IF / TAP_IF có ảnh mẫu cắt quanh điểm chạm. Vùng trơn thì giữ TAP."""
        frame = self._frame_before(tp)
        if frame is None:
            return a
        sw, sh = self.screen_w, self.screen_h
        if frame.size != (sw, sh):
            frame = frame.resize((sw, sh), RS_LANCZOS)
        x, y, h = int(a["x"]), int(a["y"]), box // 2
        tx, ty = x, y                                    # tâm ảnh mẫu (mặc định = điểm chạm)
        moving_note = ""
        fr = []
        try:
            if tp is None:
                tp = time.time()
            fr = [f[2] for f in list(self._frames) if f[1] == self.serial and tp - 4.0 <= f[0] <= tp - 0.25]
            res_ = pick_stable_box(fr[-5:], x, y, min(box, 90), sw, sh) if len(fr) >= 2 else None
            if res_:
                here_m, best = res_
                if here_m > 3.0 and best and best[2] < min(3.0, here_m * 0.5):
                    h = min(box, 90) // 2                # điểm chạm đang có hình động → lấy ô đứng yên gần đó
                    tx, ty = x + best[0], y + best[1]
                    moving_note = f" (né hình động: ảnh lệch {best[0]},{best[1]})"
                elif here_m > 3.0:
                    moving_note = " (⚠ quanh điểm chạm toàn hình động)"
        except Exception as e:
            print(f"[STABLE] {e}")
        x1, y1, x2, y2 = max(0, tx - h), max(0, ty - h), min(sw, tx + h), min(sh, ty + h)
        if x2 - x1 < 30 or y2 - y1 < 30:
            return a
        crop = frame.crop((x1, y1, x2, y2))
        use_col = bool(getattr(self, "rec_col_var", None) and self.rec_col_var.get()) and not moving_note
        col_hex = ""
        if use_col:
            rgb = avg_color(frame, x, y)
            col_hex = f"{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
        try:
            from PIL import ImageStat
            if ImageStat.Stat(crop.convert("L")).stddev[0] < 8:
                if col_hex:                                # vùng trơn: ảnh vô dụng nhưng MÀU thì rất chắc
                    ca = {"type": "tap_color", "x": x, "y": y, "color": col_hex, "tol": 30,
                          "timeout": float(self._int(self.rec_wait_var, 10)) if kind == "wait_tap_if" else 0.0,
                          "fallback": bool(getattr(self, "rec_fb_var", None) and self.rec_fb_var.get()),
                          "note": "rec+màu (vùng trơn)"}
                    if a.get("res"):
                        ca["res"] = a["res"]
                    return ca
                a["note"] = "rec (vùng trơn → giữ TAP)"
                return a
        except Exception:
            pass
        self._rec_n += 1
        path = os.path.join(self.templates_dir, f"rec_{time.strftime('%m%d_%H%M%S')}_{self._rec_n:03d}.png")
        try:
            crop.save(path, "PNG")
        except Exception:
            return a
        # Hình động trong ô ảnh mẫu: mặt nạ bỏ phần động; động gần hết → lưu thêm 2 trạng thái khác của nút
        mask_note, alts = "", []
        try:
            crops = [crop]
            for f in fr[-6:]:
                kx, ky = f.size[0] / float(sw), f.size[1] / float(sh)
                crops.append(f.crop((int(x1 * kx), int(y1 * ky), int(x2 * kx), int(y2 * ky))).resize(crop.size))
            mk, pct = make_motion_mask(crops)
            if mk is not None:
                mk.save(mask_path(path), "PNG")
                mask_note = f" 🎭bỏ {pct:.0f}% phần động"
            elif pct > 80 and len(crops) >= 3:
                from PIL import ImageChops, ImageStat
                ranked = sorted(crops[1:], key=lambda c: -sum(ImageStat.Stat(ImageChops.difference(c, crop)).mean))
                stem = os.path.splitext(path)[0]
                for k_, c_ in enumerate(ranked[:2], 1):
                    if sum(ImageStat.Stat(ImageChops.difference(c_, crop)).mean) < 30:
                        break                            # khác quá ít → không cần thêm
                    ap = f"{stem}_s{k_}.png"
                    c_.save(ap, "PNG")
                    alts.append(os.path.abspath(ap))
                if alts:
                    mask_note = f" (+{len(alts)} trạng thái khác của nút)"
        except Exception as e:
            print(f"[MASK] {e}")
        new = {"type": kind, "path": os.path.abspath(path), "x": x, "y": y, "radius": 60,
               "min_score": 0.75, "exact": False, "note": "rec+ảnh" + moving_note + mask_note}
        if alts:
            new["alts"] = alts
        # tâm ảnh mẫu thật (ô sát mép màn hình bị cắt bớt → tâm lệch khỏi điểm chạm)
        ccx, ccy = (x1 + x2) // 2, (y1 + y2) // 2
        if (ccx, ccy) != (x, y):
            new["off"] = [ccx - x, ccy - y]
        if getattr(self, "rec_fb_var", None) and self.rec_fb_var.get():
            new["fallback"] = True
        if col_hex:
            new["color"], new["ctol"] = col_hex, 30
            new["note"] += "+màu"
        if kind == "wait_tap_if":
            new.update(timeout=self._int(self.rec_wait_var, 10), fail="")
        return new

    def _attach_images(self, acts):
        """Ghi chạm kèm ảnh: đổi TAP đã ghi thành lệnh ảnh + toạ độ, rút SLEEP ngay trước nó."""
        if not self.rec_img_var.get():
            for a in acts:
                tp = a.pop("_tp", None)
                if a.get("type") == "tap" and str(a.get("note", "")).startswith("rec"):
                    self._last_tap = (a, tp)          # để nút "📷+ Ảnh cho TAP vừa ghi" gắn ảnh sau
            return acts
        kind = "tap_if" if self.rec_kind_var.get() == "TAP_IF" else "wait_tap_if"
        box = max(40, self._int(self.rec_box_var, 120))
        cap = self._int(self.rec_cap_var, 0)
        out = []
        for a in acts:
            tp = a.pop("_tp", None)
            if a.get("type") == "tap" and str(a.get("note", "")).startswith("rec"):
                new = self._tap_with_image(a, tp, kind, box)
                if new is not a and kind == "wait_tap_if" and cap > 0:
                    prev = out[-1] if out else (self.actions[-1] if self.actions else None)
                    if prev and prev.get("type") == "sleep" and prev.get("ms", 0) > cap:
                        prev.setdefault("rec_ms", prev["ms"])   # nhớ thời gian thật để trả lại được
                        prev["ms"] = cap        # WAIT_TAP_IF tự chờ ảnh -> không cần SLEEP dài
                a = new
            out.append(a)
        return out

    def _control_record(self, act):
        """Chế độ điều khiển: chỉ ghi lệnh khi đang ▶ Ghi (có cả khoảng chờ giữa 2 lần bấm)."""
        if not self._recording or self._rec_paused:
            return
        now = time.time()
        acts = []
        last = getattr(self, "_ctl_last", None)
        if last is not None and 0.05 < now - last < 120:
            acts.append({"type": "sleep", "ms": round((now - last) * 100) * 10})
        self._ctl_last = now
        if act.get("type") == "tap" and not act.get("_tp"):
            act["_tp"] = now + 1.0          # click trên ảnh: khung đang hiện chính là màn hình TRƯỚC lúc bấm
        # bấm trên PhoneWall: đã có _tp = lúc nhấn chuột → lấy ảnh mẫu từ khung TRƯỚC lúc bấm,
        # không phải khung mới nhất (lúc đó nút có thể đã biến mất / màn hình đã chuyển)
        acts.append(act)
        self._rec_add(acts)

    def _on_mode_change(self):
        hints = {
            "tap": "Mode TAP: click trên ảnh để thêm TAP.",
            "swipe": "Mode SWIPE: nhấn giữ chuột và kéo trên ảnh để tạo vuốt.",
            "long": "Mode NHẤN GIỮ: click trên ảnh để thêm nhấn giữ (thời gian ở phần Tùy chọn).",
            "pixel": "Mode MÀU: click 1 điểm để tạo PIXEL_IF theo màu tại đó.",
            "motion": "Mode VẬT ĐỘNG → bấm: click vào giữa vùng vật hay chạy qua → lệnh chờ thấy vật chuyển động trong vùng đó rồi bấm vào nó.",
            "colortap": "Mode MÀU → bấm: click vào giữa nút (chỗ màu đặc trưng) → lệnh chờ đúng màu ở điểm đó rồi bấm.",
            "select": "Mode CHỌN: kéo khung quanh các điểm để chọn nhiều lệnh (giữ Ctrl/Shift = chọn thêm). "
                      "Click 1 điểm = chọn lệnh đó. Kéo điểm ĐANG CHỌN (đỏ) = dời cả nhóm.",
        }
        self.info_label.config(text=hints.get(self.mode.get(), ""))

    def _log(self, msg):
        sink = getattr(self._tls, "sink", None)     # đang chạy thử nhiều máy: ghi vào cửa sổ kết quả
        if sink:
            sink(msg)
            return
        print(msg)
        self.after(0, lambda m=msg: self.info_label.config(text=m))

    @staticmethod
    def _int(var, default):
        try:
            return int(float(var.get()))
        except Exception:
            return default

    # ------------------------------------------------------------------
    # Device
    # ------------------------------------------------------------------
    def cancel_mode(self):
        self._pick_cb = None
        self.canvas.delete("pick")
        if self.temp_line:
            self.canvas.delete(self.temp_line)
            self.temp_line = None
        self.swipe_start = None
        if self.crop_rect:
            self.canvas.delete(self.crop_rect)
            self.crop_rect = None
        self.crop_start = None
        self.mode.set("tap")
        self.info_label.config(text="Đã hủy. Mode: TAP — click trên ảnh để lấy tọa độ.")

    def restart_adb(self):
        """KHÔNG kill-server: server 5037 dùng chung cho cả 3 tool, tắt nó = mọi máy mất ADB + mất Mạng USB.
        Chỉ nối lại các máy offline / unauthorized rồi quét lại."""
        self.info_label.config(text="Đang nối lại máy offline...")
        self.update()
        exe = get_adb_exe()
        run_cmd([exe, "reconnect", "offline"], timeout=10)
        time.sleep(2)
        self.refresh_devices()

    def refresh_devices(self):
        self.info_label.config(text="Đang quét thiết bị...")
        self.update()
        self._devs = list_devices()
        self._relabel_devices()
        exe = get_adb_exe()
        if self._devs:
            if not self.serial or self.serial not in self._devs:
                self.device_combo.current(0)
                self.on_device_select()
            self.info_label.config(text=f"Tìm thấy {len(self._devs)} máy. ADB: {exe}")
        else:
            self.device_var.set("")
            self.serial = None
            self.info_label.config(text=f"Không thấy máy (tự quét lại mỗi 3 giây). ADB: {exe}"
                                        + (f"\n⚠ {ADB_WARN}" if ADB_WARN else ""))
        if DN and self._devs:
            devs = list(self._devs)

            def work():
                if DN.prefetch_ids(devs):
                    self.after(0, self._relabel_devices)
            threading.Thread(target=work, daemon=True).start()
        if DN and not getattr(self, "_names_watching", False):
            self._names_watching = True
            DN.watch_tk(self, self._relabel_devices)

    def _rescan_bg(self):
        """Chưa có máy → quét lại ngầm (không đứng giao diện); thấy máy thì tự chọn và chụp."""
        self._rescanning = True
        self._last_rescan = time.time()

        def work():
            devs = list_devices()

            def done():
                self._rescanning = False
                if devs and not self.serial:
                    self.refresh_devices()
            self.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def _relabel_devices(self):
        """Cập nhật tên hiển thị (khi tool khác đổi tên), giữ nguyên máy đang chọn."""
        labels = []
        self._serial_map = {}
        devs = list(getattr(self, "_devs", []))
        nums = device_numbers(devs)                     # số #n giống View Phone / toolclick
        devs.sort(key=lambda d: nums.get(d, 10 ** 6))
        self._devs = devs
        for s in devs:
            nick = get_nickname(s)
            label = f"#{nums.get(s, '?')} " + (f"{nick} ({s})" if nick else s)
            labels.append(label)
            self._serial_map[label] = s
        self.device_combo["values"] = labels
        if self.serial:
            keep = next((l for l, s in self._serial_map.items() if s == self.serial), None)
            if keep and keep != self.device_var.get():
                self.device_var.set(keep)

    def on_device_select(self, event=None):
        old = self.serial
        if SCRCPY_OK and old and not (self._compare is not None and _alive(self._compare) and self._compare.serial == old):
            try:
                _SL.close(old)                               # máy cũ: đóng kênh hình cho đỡ tốn CPU
            except Exception:
                pass
        label = self.device_var.get() or ""
        self.serial = self._serial_map.get(label, label) or None
        if not self.serial:
            return
        nick = get_nickname(self.serial)
        show = f"{nick} | {self.serial}" if nick else self.serial
        self.info_label.config(text=f"Device: {show} | Đang chụp màn hình...")
        serial = self.serial

        def work():
            size = get_screen_size(serial)
            if size and serial == self.serial and self.original_img is None:
                self.screen_w, self.screen_h = size
        threading.Thread(target=work, daemon=True).start()
        self.after(200, self.capture_screen)

    def rename_device(self):
        if not self.serial:
            messagebox.showwarning("Chưa chọn", "Hãy chọn thiết bị trước.")
            return
        current = get_nickname(self.serial)
        name = simpledialog.askstring("Đặt tên máy", f"Tên cho {self.serial}:", initialvalue=current)
        if name is None:
            return
        if DN and name.strip():
            dup = DN.find_duplicate(name, self.serial)
            if dup and not messagebox.askyesno("Trùng tên", f"Tên «{name.strip()}» đang dùng cho máy {dup}.\n"
                                                             "Vẫn đặt trùng?"):
                return
        set_nickname(self.serial, name)
        self._relabel_devices()
        if DN:
            self.info_label.config(text=f"Đã đặt tên «{name.strip() or '(xóa tên)'}» — View Phone và toolclick "
                                        "tự cập nhật sau ~2 giây.")
        else:
            messagebox.showinfo("Đã lưu", "Thiếu file device_names.py nên tên chỉ lưu trong adb_gui_config.json.")

    # ------------------------------------------------------------------
    # Chụp & hiển thị màn hình
    # ------------------------------------------------------------------
    def capture_screen(self, silent=False):
        if not self.serial:
            if not silent:
                messagebox.showwarning("Chưa chọn device", "Hãy chọn thiết bị trước.")
            return
        if self._capturing:
            return
        self._capturing = True
        serial = self.serial
        if not silent:
            self.info_label.config(text="Đang chụp màn hình...")

        def work():
            t0 = time.time()
            img = grab_scrcpy(serial)
            self._cap_src = "scrcpy" if img is not None else "adb"
            if img is None:
                img = grab_screen(serial, fast=True)
            self._cap_cost = time.time() - t0
            if img is not None and self._recording:
                self._frames.append((t0, serial, img))
            self.after(0, lambda: self._on_captured(img, silent, serial))
        threading.Thread(target=work, daemon=True).start()

    def _on_captured(self, img, silent, serial=None):
        self._capturing = False
        if serial is not None and serial != self.serial:
            return  # đã đổi sang máy khác trong lúc chụp
        if img is None:
            if not silent:
                messagebox.showerror("Lỗi", "Không chụp được màn hình. Kiểm tra kết nối ADB.")
                self.info_label.config(text="Chụp màn hình thất bại.")
            return
        if self.swipe_start or self.crop_start:
            return  # đang kéo chuột thì không thay ảnh
        if silent and same_image(self.original_img, img):
            return  # màn hình không đổi → giữ nguyên (không nháy, giữ khung template đang thử)
        self.original_img = img
        self.screen_w, self.screen_h = img.size
        self._display_image()
        if not silent:
            self.info_label.config(text=f"Đã chụp: {self.screen_w}x{self.screen_h} | Mode: {self.mode.get().upper()}")

    def _schedule_redisplay(self):
        if self._redisplay_job:
            self.after_cancel(self._redisplay_job)
        self._redisplay_job = self.after(120, self._display_image)

    def _display_image(self):
        self._redisplay_job = None
        if self.original_img is None:
            return
        cw = self.canvas.winfo_width()
        ch = self.canvas.winfo_height()
        if cw < 50 or ch < 50:
            self.after(100, self._display_image)
            return
        iw, ih = self.original_img.size
        scale = min(cw / iw, ch / ih, 1.0)
        self.scale = scale
        nw, nh = max(1, int(iw * scale)), max(1, int(ih * scale))
        self.offset_x = (cw - nw) // 2
        self.offset_y = (ch - nh) // 2
        live = getattr(self, "_cap_src", "") == "scrcpy" and self.auto_var.get()
        resized = self.original_img.resize((nw, nh), Image.BILINEAR if live else RS_LANCZOS)
        self.photo = ImageTk.PhotoImage(resized)
        self.canvas.delete("all")
        self.canvas.create_image(self.offset_x, self.offset_y, anchor="nw", image=self.photo, tags="screen")
        self.temp_line = None
        self.crop_rect = None
        self._redraw_markers()

    def _canvas_to_device(self, cx, cy):
        dx = int((cx - self.offset_x) / self.scale)
        dy = int((cy - self.offset_y) / self.scale)
        dx = max(0, min(self.screen_w - 1, dx))
        dy = max(0, min(self.screen_h - 1, dy))
        return dx, dy

    def _device_to_canvas(self, x, y):
        return self.offset_x + x * self.scale, self.offset_y + y * self.scale

    def _redraw_markers(self):
        c = self.canvas
        c.delete("marker")
        if self.original_img is None or not self.show_markers_var.get():
            return
        cur = (self.screen_w, self.screen_h)

        def P(a, x, y):
            x, y = scale_xy(a.get("res"), cur, x, y)
            return self._device_to_canvas(x, y)

        self._draw_markers(c, P)

    def _marker_indices(self, sel):
        """Các bước được vẽ, theo ô 'Hiện điểm đã ghi'."""
        n = len(self.actions)
        mode = self.marker_mode_var.get() if getattr(self, "marker_mode_var", None) else MARKER_MODES[0]
        if mode == MARKER_MODES[1]:          # chỉ bước đang chọn
            return sorted(i for i in sel if 0 <= i < n)
        if mode == MARKER_MODES[2]:          # 3 bước mới ghi (+ bước đang chọn)
            return sorted(set(range(max(0, n - 3), n)) | {i for i in sel if 0 <= i < n})
        return list(range(n))

    def _draw_markers(self, c, P):
        """Vẽ các điểm TAP / SWIPE / NHẤN GIỮ lên canvas c. P(action, x, y) → toạ độ trên canvas."""
        sel = set(self._sel_actions())

        for i in self._marker_indices(sel):
            a = self.actions[i]
            t = a.get("type")
            hi = i in sel
            col = "red" if hi else "#ffa500"
            r = 7 if hi else 4
            w = 2 if hi else 1
            if t in ("tap", "long_press", "pixel_if", "tap_color", "wait_still", "tap_motion"):
                cx, cy = P(a, a.get("x", 0), a.get("y", 0))
                if t == "tap_color":
                    try:
                        fill = "#" + str(a.get("color", "FFFFFF"))[:6]
                        c.winfo_rgb(fill)
                    except Exception:
                        fill = ""
                    c.create_rectangle(cx - r - 1, cy - r - 1, cx + r + 1, cy + r + 1, fill=fill,
                                       outline="red" if hi else "cyan", width=w + 1,
                                       tags=("marker", "msel") if hi else "marker")
                elif t == "pixel_if":
                    c.create_rectangle(cx - r, cy - r, cx + r, cy + r, outline="red" if hi else "magenta",
                                       width=w, tags=("marker", "msel") if hi else "marker")
                elif t in ("tap_motion", "wait_still"):
                    rad = float(a.get("radius", 0) or 0)
                    if t == "wait_still" and rad <= 0:
                        continue                         # chờ cả màn hình: không có điểm để vẽ
                    ex, _ = P(a, a.get("x", 0) + rad, a.get("y", 0))
                    R = max(r + 2, abs(ex - cx))
                    c.create_oval(cx - R, cy - R, cx + R, cy + R, outline="red" if hi else ("#00e0ff" if t == "tap_motion" else "#aaaaaa"),
                                  width=w + 1, dash=(4, 3), tags=("marker", "msel") if hi else "marker")
                    c.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill="#00e0ff" if t == "tap_motion" else "#aaaaaa",
                                  outline="", tags=("marker", "msel") if hi else "marker")
                elif t == "long_press":
                    c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=col, width=w + 1, dash=(2, 2), tags=("marker", "msel") if hi else "marker")
                else:
                    c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=col, width=w, tags=("marker", "msel") if hi else "marker")
                label = f"#{i + 1}" + (f" ({a.get('x')},{a.get('y')})" if hi else "")
                c.create_text(cx + r + 3, cy - r - 2, text=label, anchor="w", tags=("marker", "msel") if hi else "marker",
                              fill="yellow" if hi else "#ddd",
                              font=("Segoe UI", 9, "bold") if hi else ("Segoe UI", 8))
            elif t == "swipe":
                x1, y1 = P(a, a["x1"], a["y1"])
                x2, y2 = P(a, a["x2"], a["y2"])
                c.create_line(x1, y1, x2, y2, fill="red" if hi else "lime", width=3 if hi else 2,
                              arrow="last", tags=("marker", "msel") if hi else "marker")
                c.create_text(x1 + 6, y1 - 8, text=f"#{i + 1}", fill="#ddd", anchor="w",
                              font=("Segoe UI", 8), tags=("marker", "msel") if hi else "marker")
            elif t == "tap_random":
                for p in a.get("points", []):
                    cx, cy = P(a, p[0], p[1])
                    c.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, outline=col, width=w, tags=("marker", "msel") if hi else "marker")
            elif t in AT_TYPES:
                # Ô vuông nét đứt = vùng chấp nhận ảnh (bán kính), chấm tròn = điểm chạm
                cx, cy = P(a, a.get("x", 0), a.get("y", 0))
                ex, _ = P(a, a.get("x", 0) + float(a.get("radius", 60)), a.get("y", 0))
                rr = max(4, abs(ex - cx))
                c.create_rectangle(cx - rr, cy - rr, cx + rr, cy + rr, outline="red" if hi else "#00c8ff",
                                   width=w, dash=(3, 2), tags=("marker", "msel") if hi else "marker")
                c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=col, width=w, tags=("marker", "msel") if hi else "marker")
                label = f"#{i + 1} 🖼" + (f" ({a.get('x')},{a.get('y')})" if hi else "")
                c.create_text(cx + rr + 3, cy - rr - 2, text=label, anchor="w", tags=("marker", "msel") if hi else "marker",
                              fill="yellow" if hi else "#9fe8ff",
                              font=("Segoe UI", 9, "bold") if hi else ("Segoe UI", 8))
            elif t in ("tap_colors", "if_colors", "screen_def") and (a.get("points") or "x" in a):
                tg = ("marker", "msel") if hi else "marker"
                for p in a.get("points") or []:
                    px_, py_ = P(a, p[0], p[1])
                    try:
                        fill = "#" + str(p[2])[:6]
                        c.winfo_rgb(fill)
                    except Exception:
                        fill = ""
                    c.create_rectangle(px_ - 4, py_ - 4, px_ + 4, py_ + 4, fill=fill,
                                       outline="red" if hi else "#ff4fd8", width=w, tags=tg)
                if "x" in a:
                    cx, cy = P(a, a["x"], a["y"])
                    c.create_oval(cx - r, cy - r, cx + r, cy + r, outline=col, width=w + 1, tags=tg)
                else:
                    cx, cy = P(a, a["points"][0][0], a["points"][0][1])
                lbl = f"#{i + 1} " + (f"🖥{screen_name(a.get('name'))}" if t == "screen_def" else "🎨")
                c.create_text(cx + 8, cy - 9, text=lbl, anchor="w", tags=tg, fill="yellow" if hi else "#ff9ff0",
                              font=("Segoe UI", 9, "bold") if hi else ("Segoe UI", 8))
            elif t == "pinch":
                import math
                tg = ("marker", "msel") if hi else "marker"
                ux, uy = math.cos(math.radians(a.get("angle", 0))), math.sin(math.radians(a.get("angle", 0)))
                for sg in (-1, 1):
                    h1, h2 = a.get("d1", 200) / 2.0 * sg, a.get("d2", 600) / 2.0 * sg
                    p1 = P(a, a["x"] + ux * h1, a["y"] + uy * h1)
                    p2 = P(a, a["x"] + ux * h2, a["y"] + uy * h2)
                    c.create_line(p1[0], p1[1], p2[0], p2[1], fill="red" if hi else "#00ff9c", width=w + 1,
                                  arrow="last", tags=tg)
                cx, cy = P(a, a["x"], a["y"])
                c.create_text(cx + 6, cy - 10, text=f"#{i + 1} 🤏", anchor="w", tags=tg, fill="#ddd",
                              font=("Segoe UI", 8))

    # ------------------------------------------------------------------
    # Rê chuột: tọa độ, %, màu, kính lúp
    # ------------------------------------------------------------------
    def on_canvas_motion(self, event):
        if self.original_img is None:
            return
        now = time.time()
        if now - self._last_hover < 0.03:
            return
        self._last_hover = now
        ix = (event.x - self.offset_x) / self.scale
        iy = (event.y - self.offset_y) / self.scale
        if not (0 <= ix < self.screen_w and 0 <= iy < self.screen_h):
            self.hover_var.set("(ngoài ảnh)")
            return
        x, y = int(ix), int(iy)
        r, g, b = self.original_img.getpixel((x, y))[:3]
        hexc = f"{r:02X}{g:02X}{b:02X}"
        self.hover_var.set(f"X:{x:>5}  Y:{y:>5}   ({x * 100 / self.screen_w:5.1f}%, {y * 100 / self.screen_h:5.1f}%)"
                           f"   RGB({r},{g},{b})  #{hexc}")
        self.swatch.config(bg="#" + hexc)
        self._update_magnifier(x, y)

    def _update_magnifier(self, x, y, R=10, Z=6):
        region = self.original_img.crop((x - R, y - R, x + R + 1, y + R + 1))
        region = region.resize(((2 * R + 1) * Z, (2 * R + 1) * Z), RS_NEAREST)
        self._mag_photo = ImageTk.PhotoImage(region)
        m = self.mag_canvas
        m.delete("all")
        m.create_image(0, 0, anchor="nw", image=self._mag_photo)
        c = R * Z
        m.create_line(c + Z / 2, 0, c + Z / 2, c, fill="red", dash=(2, 2))
        m.create_line(c + Z / 2, c + Z, c + Z / 2, (2 * R + 1) * Z, fill="red", dash=(2, 2))
        m.create_line(0, c + Z / 2, c, c + Z / 2, fill="red", dash=(2, 2))
        m.create_line(c + Z, c + Z / 2, (2 * R + 1) * Z, c + Z / 2, fill="red", dash=(2, 2))
        m.create_rectangle(c, c, c + Z, c + Z, outline="red")

    # ------------------------------------------------------------------
    # Đồng hồ
    # ------------------------------------------------------------------
    def _timer_tick(self):
        if not self._timer_running:
            return
        elapsed = self._timer_elapsed + (time.time() - self._timer_start_ts)
        self.timer_var.set(f"{int(elapsed // 60):02d}:{elapsed % 60:04.1f}")
        self.after(100, self._timer_tick)

    def _timer_start(self):
        if not self._timer_running:
            self._timer_start_ts = time.time()
            self._timer_running = True
            self._timer_tick()

    def _timer_stop(self):
        if self._timer_running:
            self._timer_elapsed += time.time() - self._timer_start_ts
            self._timer_running = False

    def _timer_reset(self):
        self._timer_running = False
        self._timer_elapsed = 0.0
        self.timer_var.set("00:00.0")

    # ------------------------------------------------------------------
    # Tự làm mới màn hình
    # ------------------------------------------------------------------
    def _toggle_auto(self):
        if self._auto_job:
            self.after_cancel(self._auto_job)
            self._auto_job = None
        if self.auto_var.get():
            if not self.serial:
                self.info_label.config(text="Chọn máy trước khi bật tự làm mới.")
            self._auto_tick()

    def _auto_tick(self):
        self._auto_job = None
        if not self.auto_var.get():
            return
        busy = self.swipe_start or self.crop_start or getattr(self, "_sel_drag", None) or self.state() == "iconic"   # đang kéo / thu nhỏ cửa sổ
        if self.serial and not self._capturing and not busy:
            self.capture_screen(silent=True)
        elif not self.serial and not getattr(self, "_rescanning", False) \
                and time.time() - getattr(self, "_last_rescan", 0) > 3:
            self._rescan_bg()
        try:
            iv = max(0.3, float(self.auto_iv_var.get()))
        except Exception:
            iv = 0.7
        if getattr(self, "_cap_src", "") == "scrcpy":
            iv = 0.12                                         # kênh scrcpy: lấy khung mới gần như tức thì
        else:
            iv = max(iv, getattr(self, "_cap_cost", 0) * 1.2)   # máy chụp chậm → giãn nhịp, không dồn lệnh adb
        self._auto_job = self.after(int(iv * 1000), self._auto_tick)

    # ------------------------------------------------------------------
    # Click / kéo trên ảnh
    # ------------------------------------------------------------------
    def on_canvas_click(self, event):
        if self.original_img is None:
            return
        if getattr(self, "_pick_cb", None):              # đang chọn điểm cho hộp thoại (nhiều điểm màu / tâm PINCH)
            dx, dy = self._canvas_to_device(event.x, event.y)
            self._pick_cb(dx, dy)
            return
        dx, dy = self._canvas_to_device(event.x, event.y)
        mode = self.mode.get()
        ctl = self.control_var.get()
        if mode == "tap" and ctl:
            self._device_input("tap", dx, dy)
            self._control_record({"type": "tap", "x": dx, "y": dy, "note": "rec"})
            self.info_label.config(text=f"Bấm ({dx},{dy}) trên máy" + (" — đã ghi" if self._recording else ""))
        elif mode == "long" and ctl:
            ms = self._int(self.long_ms_var, 800)
            self._device_input("swipe", dx, dy, dx, dy, ms)
            self._control_record({"type": "long_press", "x": dx, "y": dy, "ms": ms})
        elif mode == "tap":
            self._add_action({"type": "tap", "x": dx, "y": dy, "note": ""})
            self.info_label.config(text=f"Đã thêm TAP ({dx},{dy})")
        elif mode == "long":
            ms = self._int(self.long_ms_var, 800)
            self._add_action({"type": "long_press", "x": dx, "y": dy, "ms": ms})
            self.info_label.config(text=f"Đã thêm NHẤN GIỮ ({dx},{dy}) {ms}ms")
        elif mode == "pixel":
            self._add_pixel_if(dx, dy)
        elif mode == "colortap":
            self._add_tap_color(dx, dy)
        elif mode == "motion":
            self._add_tap_motion(dx, dy)
        elif mode == "swipe":
            self.swipe_start = (event.x, event.y, dx, dy)
            self.temp_line = self.canvas.create_line(event.x, event.y, event.x, event.y,
                                                     fill="cyan", width=3, dash=(4, 2))
        elif mode == "crop":
            self.crop_start = (event.x, event.y)
            if self.crop_rect:
                self.canvas.delete(self.crop_rect)
            self.crop_rect = self.canvas.create_rectangle(event.x, event.y, event.x, event.y,
                                                          outline="orange", width=2, dash=(4, 2))
        elif mode == "select":
            add = bool(event.state & 0x0005)                 # Shift / Ctrl = chọn thêm
            sel = set(self._sel_actions())
            hit = self._marker_at(event.x, event.y)
            if hit is not None and hit in sel and not add:
                self._sel_drag = {"move": True, "x": event.x, "y": event.y, "sel": sorted(sel)}
                return
            self._sel_drag = {"move": False, "x": event.x, "y": event.y, "add": add, "hit": hit,
                              "rect": self.canvas.create_rectangle(event.x, event.y, event.x, event.y,
                                                                   outline="#00e5ff", width=1, dash=(3, 3))}

    # ---------- Mode CHỌN: chọn / dời nhiều điểm trên ảnh ----------
    def _marker_points(self, a):
        """Các điểm (toạ độ trên canvas) của 1 lệnh."""
        cur = (self.screen_w, self.screen_h)
        res = a.get("res")
        t = a.get("type")
        pts = []
        try:
            if t == "swipe":
                pts = [(a["x1"], a["y1"]), (a["x2"], a["y2"])]
            elif t == "tap_random":
                pts = [tuple(p[:2]) for p in a.get("points", [])]
            elif a.get("x") is not None and a.get("y") is not None and t in COORD_TYPES:
                pts = [(a["x"], a["y"])]
        except Exception:
            return []
        return [self._device_to_canvas(*scale_xy(res, cur, x, y)) for x, y in pts]

    def _marker_at(self, cx, cy, r=12):
        best, bd = None, r * r
        for i, a in enumerate(self.actions):
            for px, py in self._marker_points(a):
                d = (px - cx) ** 2 + (py - cy) ** 2
                if d <= bd:
                    best, bd = i, d
        return best

    def _select_release(self, event):
        st = getattr(self, "_sel_drag", None)
        self._sel_drag = None
        if not st:
            return
        if st["move"]:
            ddx, ddy = (event.x - st["x"]) / self.scale, (event.y - st["y"]) / self.scale
            if abs(ddx) + abs(ddy) < 2:
                return
            sw, sh = self.screen_w, self.screen_h
            for i in st["sel"]:
                a = self.actions[i]
                rw, rh = (a.get("res") or [sw, sh])[:2]
                kx, ky = rw / float(sw), rh / float(sh)

                def mv(x, y):
                    return (max(0, min(rw - 1, int(round(x + ddx * kx)))),
                            max(0, min(rh - 1, int(round(y + ddy * ky)))))
                if a.get("type") == "swipe":
                    a["x1"], a["y1"] = mv(a["x1"], a["y1"])
                    a["x2"], a["y2"] = mv(a["x2"], a["y2"])
                elif a.get("type") == "tap_random":
                    a["points"] = [list(mv(p[0], p[1])) for p in a.get("points", [])]
                elif a.get("x") is not None:
                    a["x"], a["y"] = mv(a["x"], a["y"])
            self._refresh_list(select=st["sel"])
            self.info_label.config(text=f"Đã dời {len(st['sel'])} lệnh ({int(ddx)},{int(ddy)}) — ↶ Hoàn tác nếu nhầm")
            return
        if st.get("rect"):
            self.canvas.delete(st["rect"])
        x1, x2 = sorted((st["x"], event.x))
        y1, y2 = sorted((st["y"], event.y))
        if x2 - x1 < 5 and y2 - y1 < 5:                  # click 1 điểm
            picked = [st["hit"]] if st["hit"] is not None else []
        else:
            picked = [i for i, a in enumerate(self.actions)
                      if any(x1 <= px <= x2 and y1 <= py <= y2 for px, py in self._marker_points(a))]
        if st["add"]:
            cur = set(self._sel_actions())
            for i in picked:                              # Ctrl/Shift: thêm (click lại điểm đã chọn = bỏ chọn)
                cur.symmetric_difference_update({i}) if len(picked) == 1 else cur.add(i)
            picked = sorted(cur)
        self._select_actions(picked)
        self.info_label.config(text=f"Đang chọn {len(picked)} lệnh" +
                               (" — dùng Xóa / Sửa / ▶ Mục chọn, hoặc kéo điểm đỏ để dời cả nhóm" if picked else ""))

    def on_canvas_drag(self, event):
        self.on_canvas_motion(event)
        st = getattr(self, "_sel_drag", None)
        if self.mode.get() == "select" and st:
            if st["move"]:
                self.canvas.move("msel", event.x - st.get("lx", st["x"]), event.y - st.get("ly", st["y"]))
                st["lx"], st["ly"] = event.x, event.y
            elif st.get("rect"):
                self.canvas.coords(st["rect"], st["x"], st["y"], event.x, event.y)
            return
        if self.mode.get() == "swipe" and self.swipe_start and self.temp_line:
            sx, sy, _, _ = self.swipe_start
            self.canvas.coords(self.temp_line, sx, sy, event.x, event.y)
        elif self.mode.get() == "crop" and self.crop_start and self.crop_rect:
            sx, sy = self.crop_start
            self.canvas.coords(self.crop_rect, sx, sy, event.x, event.y)

    def on_canvas_release(self, event):
        if self.mode.get() == "select":
            self._select_release(event)
            return
        if self.mode.get() == "swipe" and self.swipe_start:
            sx, sy, dx1, dy1 = self.swipe_start
            dx2, dy2 = self._canvas_to_device(event.x, event.y)
            dur = self._int(self.swipe_dur_var, 400)
            if self.temp_line:
                self.canvas.delete(self.temp_line)
            self.swipe_start = None
            self.temp_line = None
            if abs(dx1 - dx2) + abs(dy1 - dy2) > 30:
                act = {"type": "swipe", "x1": dx1, "y1": dy1, "x2": dx2, "y2": dy2,
                       "dur": dur, "curve": self.use_curve_var.get()}
                if self.control_var.get():
                    self._device_input("swipe", dx1, dy1, dx2, dy2, dur)
                    self._control_record(act)
                else:
                    self._add_action(act)
        elif self.mode.get() == "crop" and self.crop_start:
            sx, sy = self.crop_start
            ex, ey = event.x, event.y
            x1, y1 = self._canvas_to_device(min(sx, ex), min(sy, ey))
            x2, y2 = self._canvas_to_device(max(sx, ex), max(sy, ey))
            if self.crop_rect:
                self.canvas.delete(self.crop_rect)
            self.crop_start = None
            self.crop_rect = None
            self.mode.set("tap")
            if abs(x2 - x1) > 15 and abs(y2 - y1) > 15 and self.original_img is not None:
                crop = self.original_img.crop((x1, y1, x2, y2))
                self._preview_and_save_template(crop, x1, y1, x2, y2)

    def _add_tap_color(self, x, y, replace_index=None):
        """Thêm (hoặc đổi dòng TAP thành) lệnh: đúng màu tại (x, y) thì bấm."""
        if self.original_img is None:
            messagebox.showwarning("Chưa có ảnh", "Hãy chụp màn hình trước.")
            return
        rgb = avg_color(self.original_img, x, y)
        color = f"{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}"
        d = tk.Toplevel(self)
        d.title("MÀU → bấm")
        d.transient(self)
        d.resizable(False, False)
        top = ttk.Frame(d, padding=10)
        top.pack(fill="both")
        sw_ = tk.Label(top, width=6, height=2, bg="#" + color, relief="solid", bd=1)
        sw_.grid(row=0, column=0, rowspan=2, padx=(0, 10))
        ttk.Label(top, text=f"Điểm ({x},{y}) — màu #{color} (trung bình 5x5 px)").grid(row=0, column=1, sticky="w")
        ttk.Label(top, text="Nên chọn giữa nút, chỗ màu đặc trưng; tránh chữ, viền, hiệu ứng nhấp nháy.",
                  foreground="#666").grid(row=1, column=1, sticky="w")
        cfg = load_config()
        tol_v = tk.IntVar(value=int(cfg.get("ct_tol", 30)))
        to_v = tk.DoubleVar(value=float(cfg.get("ct_timeout", 10)))
        fb_v = tk.BooleanVar(value=bool(self.rec_fb_var.get()) if hasattr(self, "rec_fb_var") else True)
        f2 = ttk.Frame(d, padding=(10, 0))
        f2.pack(fill="x")
        ttk.Label(f2, text="Sai số màu cho phép (0–255, nên 20–40):").grid(row=0, column=0, sticky="w")
        ttk.Spinbox(f2, from_=0, to=255, textvariable=tol_v, width=6).grid(row=0, column=1, padx=4)
        ttk.Label(f2, text="Chờ tối đa (giây, 0 = kiểm tra 1 lần):").grid(row=1, column=0, sticky="w")
        ttk.Spinbox(f2, from_=0, to=3600, increment=1, textvariable=to_v, width=6).grid(row=1, column=1, padx=4)
        ttk.Checkbutton(f2, text="Sai màu / hết giờ → vẫn bấm theo toạ độ (không dừng script)",
                        variable=fb_v).grid(row=2, column=0, columnspan=2, sticky="w", pady=4)
        res = {}

        def ok(e=None):
            try:
                res.update(tol=max(0, min(255, int(tol_v.get()))), timeout=max(0.0, float(to_v.get())),
                           fb=bool(fb_v.get()))
            except Exception:
                messagebox.showerror("Sai số liệu", "Nhập số.", parent=d)
                return
            d.destroy()
        bt = ttk.Frame(d, padding=10)
        bt.pack(fill="x")
        ttk.Button(bt, text="OK", command=ok).pack(side="right")
        ttk.Button(bt, text="Huỷ", command=d.destroy).pack(side="right", padx=4)
        d.bind("<Return>", ok)
        d.bind("<Escape>", lambda e: d.destroy())
        d.grab_set()
        self.wait_window(d)
        if not res:
            return
        try:
            cfg = load_config()
            cfg["ct_tol"], cfg["ct_timeout"] = res["tol"], res["timeout"]
            save_config(cfg)
        except Exception:
            pass
        act = {"type": "tap_color", "x": x, "y": y, "color": color, "tol": res["tol"],
               "timeout": res["timeout"], "fallback": res["fb"]}
        if replace_index is not None:
            old = self.actions[replace_index]
            for k in ("note", "name"):
                if old.get(k):
                    act[k] = old[k]
            act["res"] = [self.screen_w, self.screen_h]
            self.actions[replace_index] = act
            self._refresh_list(select=[replace_index])
        else:
            self._add_action(act)
        self.info_label.config(text=f"Đã thêm {'WAIT_TAP_COLOR' if res['timeout'] > 0 else 'TAP_COLOR'} "
                                    f"({x},{y}) #{color} ±{res['tol']}")

    def toggle_color_on_images(self):
        """Lệnh ảnh đang chọn: thêm màu tại điểm chạm (thấy ảnh HOẶC đúng màu là bấm). Đã có màu hết thì bỏ màu."""
        idx = [i for i in self._sel_actions() if self.actions[i].get("type") in AT_TYPES]
        if not idx:
            messagebox.showinfo("Ảnh HOẶC màu", "Chọn các dòng TAP_IF / WAIT_TAP_IF / IF_IMG_AT.")
            return
        if all(self.actions[i].get("color") for i in idx):
            for i in idx:
                self.actions[i].pop("color", None)
                self.actions[i].pop("ctol", None)
            self._refresh_list(select=idx)
            self.info_label.config(text=f"Đã bỏ màu ở {len(idx)} lệnh ảnh.")
            return
        if self.original_img is None:
            messagebox.showwarning("Chưa có ảnh", "Chụp màn hình trước (máy đang ở đúng cảnh của các lệnh này).")
            return
        tol = simpledialog.askinteger("Ảnh HOẶC màu", "Sai số màu cho phép (0–255, nên 20–40):",
                                      initialvalue=30, minvalue=0, maxvalue=255)
        if tol is None:
            return
        done = []
        for i in idx:
            a = self.actions[i]
            if a.get("color"):
                continue
            x, y = int(a["x"]), int(a["y"])
            res = a.get("res")
            if res and list(res) != [self.screen_w, self.screen_h]:
                x, y = scale_xy(res, (self.screen_w, self.screen_h), x, y)
            rgb = avg_color(self.original_img, x, y)
            a["color"], a["ctol"] = f"{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}", tol
            done.append(f"#{i + 1}=#{a['color']}")
        self._refresh_list(select=idx)
        self.info_label.config(text=f"Đã thêm màu cho {len(done)} lệnh: " + ", ".join(done[:6])
                                    + (" ..." if len(done) > 6 else "")
                                    + " — chạy: thấy ảnh HOẶC đúng màu là bấm.")

    def _sel_at(self, kinds=AT_TYPES):
        return [i for i in self._sel_actions() if self.actions[i].get("type") in kinds]

    def _tpl_box(self, a, path=None):
        """Ô ảnh mẫu của lệnh ảnh trên màn hình hiện tại: (x1, y1, x2, y2, (w, h)) theo toạ độ Coord."""
        path = path or a.get("path", "")
        tw, th = Image.open(path).size
        sw, sh = self.screen_w, self.screen_h
        res = a.get("res") or [sw, sh]
        tpl_res = a.get("tpl_res") or res
        k = sw / float(tpl_res[0] or sw)
        off = a.get("off") or [0, 0]
        cx, cy = scale_xy(res, (sw, sh), a["x"] + off[0], a["y"] + off[1])
        w, h = max(4, int(round(tw * k))), max(4, int(round(th * k)))
        x1, y1 = max(0, cx - w // 2), max(0, cy - h // 2)
        return x1, y1, min(sw, x1 + w), min(sh, y1 + h), (tw, th)

    def make_mask_selected(self):
        """🎭 Quay ~2 giây khung hình của máy → điểm nào đổi trong ô ảnh mẫu = phần động → mặt nạ bỏ qua."""
        idx = [i for i in self._sel_at() if os.path.isfile(self.actions[i].get("path", ""))]
        if not idx:
            messagebox.showinfo("🎭 Mặt nạ", "Chọn các dòng TAP_IF / WAIT_TAP_IF / IF_IMG_AT có ảnh mẫu.")
            return
        if not self.serial:
            return
        serial = self.serial
        self.info_label.config(text="🎭 Đang quay màn hình máy 2 giây để tìm phần hình động... (đừng bấm gì trên máy)")

        def work():
            frames = []
            for _ in range(9):
                img = grab_screen(serial, fast=True, live=True)
                if img is not None:
                    frames.append(img)
                time.sleep(0.25)
            out = []
            for i in idx:
                a = self.actions[i]
                try:
                    x1, y1, x2, y2, tsz = self._tpl_box(a)
                    crops = []
                    for f in frames:
                        kx, ky = f.size[0] / float(self.screen_w), f.size[1] / float(self.screen_h)
                        crops.append(f.crop((int(x1 * kx), int(y1 * ky), int(x2 * kx), int(y2 * ky))).resize(tsz))
                    mk, pct = make_motion_mask(crops)
                    mp = mask_path(a["path"])
                    if mk is not None:
                        mk.save(mp, "PNG")
                        out.append(f"#{i + 1}: bỏ {pct:.0f}% phần động")
                    elif pct < 3:
                        out.append(f"#{i + 1}: ô ảnh đứng yên — không cần mặt nạ")
                    else:
                        out.append(f"#{i + 1}: {pct:.0f}% ô ảnh đang động → nên dùng '➕ Thêm ảnh trạng thái khác' hoặc màu")
                except Exception as e:
                    out.append(f"#{i + 1}: lỗi {e}")
            self.after(0, lambda: (self._refresh_list(select=idx),
                                   self.info_label.config(text="🎭 " + " | ".join(out)[:300])))
        threading.Thread(target=work, daemon=True).start()

    def set_scale_selected(self):
        idx = self._sel_at()
        if not idx:
            self.info_label.config(text="Chọn các dòng TAP_IF / WAIT_TAP_IF / IF_IMG_AT.")
            return
        sc = self.actions[idx[0]].get("scale") or [0.85, 1.15]
        v = simpledialog.askstring("↔ SCALE", "Nút phóng to / thu nhỏ trong khoảng nào? (vd 0.85-1.15)\n"
                                   "Để trống = tắt. Bật làm tìm ảnh chậm hơn 2–3 lần → chỉ bật cho nút cần.",
                                   initialvalue=f"{sc[0]:g}-{sc[1]:g}", parent=self)
        if v is None:
            return
        v = v.strip()
        try:
            if v:
                lo, _, hi = v.partition("-")
                lo, hi = float(lo), float(hi or lo)
                lo, hi = max(0.5, min(lo, hi)), min(2.0, max(lo, hi))
                if hi - lo < 0.02:
                    raise ValueError
        except ValueError:
            messagebox.showerror("Sai định dạng", "Ví dụ: 0.85-1.15", parent=self)
            return
        for i in idx:
            if v:
                self.actions[i]["scale"] = [round(lo, 2), round(hi, 2)]
            else:
                self.actions[i].pop("scale", None)
        self._refresh_list(select=idx)
        self.info_label.config(text=(f"↔ SCALE={lo:g}-{hi:g}" if v else "Tắt SCALE") + f" cho {len(idx)} lệnh")

    def capture_frames_selected(self):
        """📸 Quay ~1.2 giây (12 khung) ô của nút động → (1) thêm 2–3 khung khác nhau làm ảnh phụ a|b|c,
        (2) mặt nạ bỏ phần nhấp nháy / glow, (3) đo nút phóng to thu nhỏ → đặt SCALE, (4) nút động tại chỗ → bật XY."""
        idx = [i for i in self._sel_at() if os.path.isfile(self.actions[i].get("path", ""))]
        if not idx:
            messagebox.showinfo("📸 Chụp nhiều khung", "Chọn các dòng TAP_IF / WAIT_TAP_IF / IF_IMG_AT có ảnh mẫu,\n"
                                "máy phải đang ở cảnh có nút đó.")
            return
        self._capture_frames_for(idx)

    def grab_frames(self, n=12, gap=0.1, serial=None):
        """Quay n khung hình liên tiếp của máy (ảnh động thật, không phải 1 ảnh tĩnh)."""
        out = []
        for _ in range(n):
            img = grab_screen(serial or self.serial, fast=True, live=True)
            if img is not None:
                out.append(img)
            time.sleep(gap)
        return out

    def _capture_frames_for(self, idx, prefix="📸 "):
        if not self.serial or not self.screen_w or not idx:
            return
        serial = self.serial
        self.info_label.config(text="📸 Đang quay 12 khung (~1.2 giây) của nút... (đừng bấm gì trên máy)")

        def work():
            frames = []
            for _ in range(12):
                img = grab_screen(serial, fast=True, live=True)
                if img is not None:
                    frames.append(img)
                time.sleep(0.1)
            res_ = [self._analyse_frames(self.actions[i], frames) for i in idx] if len(frames) >= 3 else \
                ["không chụp được đủ khung hình"]
            self.after(0, lambda: (self._refresh_list(select=idx),
                                   self.info_label.config(text=prefix + " | ".join(
                                       f"#{i + 1}: {r}" for i, r in zip(idx, res_))[:400])))
        threading.Thread(target=work, daemon=True).start()

    def _analyse_frames(self, a, frames):
        try:
            x1, y1, x2, y2, tsz = self._tpl_box(a)
            crops = []
            for f in frames:
                kx, ky = f.size[0] / float(self.screen_w), f.size[1] / float(self.screen_h)
                crops.append(f.crop((int(x1 * kx), int(y1 * ky), int(x2 * kx), int(y2 * ky))).resize(tsz))
            notes = []
            g = lambda im: np.asarray(im.convert("L"), dtype=np.float32)
            base = g(Image.open(a["path"]).convert("RGB").resize(tsz))
            # 1) đo cỡ + vị trí khớp từng khung (ô nới rộng 35%)
            w_, h_ = x2 - x1, y2 - y1
            ex1, ey1 = max(0, x1 - int(w_ * 0.35)), max(0, y1 - int(h_ * 0.35))
            ex2, ey2 = min(self.screen_w, x2 + int(w_ * 0.35)), min(self.screen_h, y2 + int(h_ * 0.35))
            tpl_res = a.get("tpl_res") or a.get("res") or [self.screen_w, self.screen_h]
            sizes, pos = [], []
            for f in frames:
                kx, ky = f.size[0] / float(self.screen_w), f.size[1] / float(self.screen_h)
                big = f.crop((int(ex1 * kx), int(ey1 * ky), int(ex2 * kx), int(ey2 * ky)))
                ratio = f.size[0] / float(tpl_res[0])
                best = None
                for s_ in scale_steps([0.8, 1.2]):
                    r_ = match_template(big, a["path"], ratio * s_)
                    if r_ is not None and (best is None or r_[0] > best[0]):
                        best = (r_[0], s_, r_[1])
                if best and best[0] >= 0.5:
                    sizes.append(best[1])
                    bx, by, bw, bh = best[2]
                    pos.append(((bx + bw / 2.0) / kx, (by + bh / 2.0) / ky))
            if len(sizes) >= 3 and max(sizes) - min(sizes) >= 0.06:
                lo_, hi_ = round(max(0.5, min(sizes) - 0.03), 2), round(min(2.0, max(sizes) + 0.03), 2)
                if a.get("scale"):                     # chụp lại → nới khoảng cũ, không làm hẹp
                    lo_, hi_ = min(lo_, a["scale"][0]), max(hi_, a["scale"][1])
                a["scale"] = [lo_, hi_]
                notes.append(f"phóng to/thu nhỏ {min(sizes):.2f}–{max(sizes):.2f} → SCALE={a['scale'][0]:g}-{a['scale'][1]:g}")
            # 2) khung khác hẳn ảnh mẫu → ảnh phụ (tối đa 3 ảnh mới, tổng ≤ 4 ảnh phụ)
            alts = [q for q in (a.get("alts") or []) if os.path.isfile(q)]
            have = [base] + [g(Image.open(q).convert("RGB").resize(tsz)) for q in alts]
            cand = sorted(crops, key=lambda c: -float(np.abs(g(c) - base).mean()))
            stem, added = os.path.splitext(a["path"])[0], 0
            for c in cand:
                if added >= 3 or len(alts) >= 4:
                    break
                gc = g(c)
                if min(float(np.abs(gc - h).mean()) for h in have) < 12:      # giống 1 ảnh đã có → bỏ
                    continue
                n = len(alts) + 1
                ap = f"{stem}_f{n}.png"
                while os.path.exists(ap):
                    n += 1
                    ap = f"{stem}_f{n}.png"
                c.save(ap, "PNG")
                alts.append(os.path.abspath(ap))
                have.append(gc)
                added += 1
            if added:
                a["alts"] = alts
                notes.append(f"+{added} ảnh khung (tổng {len(alts) + 1} ảnh)")
            # 3) mặt nạ phần nhấp nháy / glow — dùng chung cho ảnh chính và ảnh phụ
            mk, pct = make_motion_mask(crops + [Image.open(a["path"]).convert("RGB").resize(tsz)])
            if mk is not None:
                for q in [a["path"]] + alts:
                    mk.resize(Image.open(q).size).save(mask_path(q), "PNG")
                notes.append(f"🎭 bỏ {pct:.0f}% phần động")
            elif pct > 80:
                notes.append(f"{pct:.0f}% ô đang động → dựa vào ảnh khung + EDGE / màu lõi")
            # 4) động tại chỗ (tâm không trôi) → bấm đúng toạ độ ghi (XY); trôi xa → nút bay, không bật XY
            moving = sizes and (pct >= 3 or added or a.get("scale"))
            if len(pos) >= 3:
                drift = max(max(p[0] for p in pos) - min(p[0] for p in pos), max(p[1] for p in pos) - min(p[1] for p in pos))
                if drift > 15 and drift > 0.25 * max(w_, h_):
                    notes.append(f"nút trôi {drift:.0f}px → KHÔNG bật XY (nên dùng 🏃 LEAD nếu nó chạy)")
                elif moving and not a.get("exact"):
                    a["exact"] = True
                    notes.append("động tại chỗ → bật XY (luôn bấm tâm đã ghi)")
            if moving and int(a.get("confirm", 1) or 1) < 2:
                a["confirm"] = 2
                notes.append("CONFIRM=2")
            return ", ".join(notes) if notes else "nút đứng yên — không cần gì thêm"
        except Exception as e:
            return f"lỗi {e}"

    def add_alt_state_selected(self):
        """➕ Cắt thêm ảnh mẫu ở đúng ô đó từ màn hình đang hiện (nút đang ở trạng thái khác: sáng/tối, có chấm đỏ...)."""
        idx = [i for i in self._sel_at() if os.path.isfile(self.actions[i].get("path", ""))]
        if not idx or self.original_img is None:
            messagebox.showinfo("➕ Trạng thái khác", "Chụp màn hình lúc nút đang ở trạng thái khác, rồi chọn dòng lệnh ảnh của nút đó.")
            return
        done = []
        for i in idx:
            a = self.actions[i]
            x1, y1, x2, y2, tsz = self._tpl_box(a)
            crop = self.original_img.crop((x1, y1, x2, y2)).resize(tsz)
            stem = os.path.splitext(a["path"])[0]
            n = len(a.get("alts") or []) + 1
            ap = f"{stem}_s{n}.png"
            while os.path.exists(ap):
                n += 1
                ap = f"{stem}_s{n}.png"
            crop.save(ap, "PNG")
            a.setdefault("alts", []).append(os.path.abspath(ap))
            done.append(f"#{i + 1}: {len(a['alts']) + 1} ảnh")
        self._refresh_list(select=idx)
        self.info_label.config(text="➕ Đã thêm trạng thái: " + ", ".join(done) + " — chạy: khớp ảnh nào cũng bấm.")

    def restore_real_sleeps(self):
        """SLEEP bị rút còn 300ms trước lệnh ảnh/màu → trả lại đúng thời gian chờ thật lúc ghi."""
        sel = self._sel_actions()
        pool = sel if sel else list(range(len(self.actions)))
        idx = [i for i in pool if self.actions[i].get("type") == "sleep" and self.actions[i].get("rec_ms")]
        if not idx:
            self.info_label.config(text="Không có SLEEP nào bị rút ngắn (hoặc script ghi bằng bản cũ, "
                                        "không còn lưu thời gian thật).")
            return
        for i in idx:
            self.actions[i]["ms"] = int(self.actions[i].pop("rec_ms"))
        self._refresh_list(select=idx)
        self.info_label.config(text=f"⏱ Đã trả {len(idx)} dòng SLEEP về thời gian chờ thật lúc ghi.")

    # ------------------------------------------------------------------
    # Lệnh mới: nhiều điểm màu · dấu hiệu màn hình · app / link · 2 ngón · so viền
    # ------------------------------------------------------------------
    def _draw_picks(self, pts):
        """Vẽ các điểm đang chọn (hộp thoại nhiều điểm màu) lên ảnh."""
        c = self.canvas
        c.delete("pick")
        for k, p in enumerate(pts):
            cx, cy = self._device_to_canvas(p[0], p[1])
            try:
                fill = "#" + str(p[2])[:6]
                c.winfo_rgb(fill)
            except Exception:
                fill = ""
            c.create_rectangle(cx - 6, cy - 6, cx + 6, cy + 6, fill=fill, outline="#ff00ff", width=2, tags="pick")
            c.create_text(cx + 9, cy - 9, text=str(k + 1), fill="#ff00ff", anchor="w",
                          font=("Segoe UI", 10, "bold"), tags="pick")

    def _script_row(self, parent, row, label, var):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=1)
        ttk.Entry(parent, textvariable=var, width=40).grid(row=row, column=1, sticky="we", padx=4, pady=1)

        def pick():
            p = filedialog.askopenfilename(parent=parent, title=label,
                                           filetypes=[("Script", "*.txt"), ("Tất cả", "*.*")])
            if p:
                var.set(p)
        ttk.Button(parent, text="…", width=3, command=pick).grid(row=row, column=2, pady=1)

    def _put_action(self, a, index, a0=None):
        """Thêm mới (index None) hoặc thay dòng index; giữ ghi chú cũ."""
        if index is not None and 0 <= index < len(self.actions):
            if a0 and a0.get("note"):
                a["note"] = a0["note"]
            self.actions[index] = a
            self._refresh_list(select=[index])
            self.info_label.config(text=f"Đã sửa lệnh #{index + 1}")
        else:
            self._add_action(a)

    def _screen_names(self):
        out = []
        for a in self.actions:
            if a.get("type") == "screen_def":
                nm = screen_name(a.get("name"))
                if nm not in out:
                    out.append(nm)
        return out

    def add_colors_cmd(self):
        self._colors_dialog("colors")

    def add_screen_def(self):
        self._colors_dialog("screen")

    def _colors_dialog(self, kind="colors", index=None):
        """Hộp thoại NHIỀU ĐIỂM MÀU: click các điểm đặc trưng lên ảnh → TAP_COLORS / WAIT_TAP_COLORS / IF_COLORS,
        hoặc dấu hiệu màn hình SCREEN_DEF (kind='screen')."""
        if self.original_img is None:
            messagebox.showwarning("Chưa có ảnh", "Chụp màn hình trước, rồi click các điểm đặc trưng lên ảnh.")
            return
        a0 = copy.deepcopy(self.actions[index]) if index is not None else {}
        cur = (self.screen_w, self.screen_h)
        pts = [list(scale_xy(a0.get("res"), cur, p[0], p[1])) + [str(p[2]).upper()] for p in a0.get("points", [])]
        win = tk.Toplevel(self)
        win.title("🖥 Dấu hiệu màn hình (SCREEN_DEF)" if kind == "screen" else "🎨 Nhiều điểm màu")
        win.transient(self)
        win.resizable(False, False)
        f = ttk.Frame(win, padding=8)
        f.pack(fill="both", expand=True)
        r = 0
        name_v = tk.StringVar(value=a0.get("name", "sanh" if not self._screen_names() else ""))
        if kind == "screen":
            ttk.Label(f, text="Tên màn hình:").grid(row=r, column=0, sticky="w")
            ttk.Entry(f, textvariable=name_v, width=24).grid(row=r, column=1, sticky="w", padx=4)
            r += 1
        ttk.Label(f, foreground="gray", wraplength=470, justify="left",
                  text="Click 3–5 điểm ĐẶC TRƯNG, KHÔNG chuyển động lên ảnh (viền nút, chữ tiêu đề, góc khung...). "
                       "Màu được lấy từ ảnh đang hiện. Nên tránh nền trời / nhân vật / hiệu ứng.").grid(
            row=r, column=0, columnspan=3, sticky="w", pady=(0, 4))
        r += 1
        lb = tk.Listbox(f, height=7, width=50, font=("Consolas", 10))
        lb.grid(row=r, column=0, columnspan=3, sticky="we")
        r += 1

        def fill():
            lb.delete(0, "end")
            for k, p in enumerate(pts):
                lb.insert("end", f"{k + 1}. ({p[0]},{p[1]})  #{p[2]}")
            self._draw_picks(pts)

        def on_pick(x, y):
            if self.original_img is None:
                return
            rgb = avg_color(self.original_img, x, y)
            pts.append([int(x), int(y), "%02X%02X%02X" % tuple(rgb[:3])])
            fill()

        bf = ttk.Frame(f)
        bf.grid(row=r, column=0, columnspan=3, sticky="w", pady=3)
        r += 1
        pick_btn = ttk.Button(bf, text="➕ Chọn điểm trên ảnh")

        def toggle_pick():
            if self._pick_cb:
                self._pick_cb = None
                pick_btn.config(text="➕ Chọn điểm trên ảnh")
            else:
                self.mode.set("tap")
                self._pick_cb = on_pick
                pick_btn.config(text="■ Xong chọn điểm")
                self.info_label.config(text="🎨 Click các điểm đặc trưng lên ảnh (bấm '■ Xong chọn điểm' khi đủ).")
        pick_btn.config(command=toggle_pick)
        pick_btn.pack(side="left", padx=2)

        def delete():
            for k in sorted(lb.curselection(), reverse=True):
                del pts[k]
            fill()
        ttk.Button(bf, text="Xoá điểm", command=delete).pack(side="left", padx=2)

        def recolor():
            if self.original_img is None:
                return
            for p in pts:
                p[2] = "%02X%02X%02X" % tuple(avg_color(self.original_img, p[0], p[1])[:3])
            fill()
        ttk.Button(bf, text="🎨 Lấy lại màu từ ảnh", command=recolor).pack(side="left", padx=2)

        def test_now():
            if not pts or self.original_img is None:
                return
            tol = self._int(tol_v, 30)
            lines, ok = [], True
            for k, p in enumerate(pts):
                rgb = avg_color(self.original_img, p[0], p[1])
                d = color_diff(rgb, p[2])
                ok = ok and d <= tol
                lines.append(f"{k + 1}. ({p[0]},{p[1]}) ảnh #{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X} / cần #{p[2]} "
                             f"→ lệch {d} {'✅' if d <= tol else '❌'}")
            messagebox.showinfo("Thử trên ảnh đang hiện", ("✅ KHỚP" if ok else "❌ KHÔNG khớp") + f" (sai số ±{tol})\n\n"
                                + "\n".join(lines), parent=win)
        ttk.Button(bf, text="🔍 Thử trên ảnh đang hiện", command=test_now).pack(side="left", padx=2)

        tol_v = tk.StringVar(value=str(a0.get("tol", 30)))
        ttk.Label(f, text="Sai số màu (±):").grid(row=r, column=0, sticky="w")
        ttk.Entry(f, textvariable=tol_v, width=6).grid(row=r, column=1, sticky="w", padx=4)
        r += 1
        mode_v = tk.StringVar(value="wait")
        xy_v = tk.StringVar()
        to_v = tk.StringVar(value=f"{float(a0.get('timeout', 10) or 10):g}")
        fb_v = tk.BooleanVar(value=bool(a0.get("fallback")))
        fail_v = tk.StringVar(value=a0.get("fail", ""))
        then_v = tk.StringVar(value=a0.get("then", ""))
        else_v = tk.StringVar(value=a0.get("else", ""))
        if kind == "colors":
            t0 = a0.get("type")
            if t0 == "if_colors":
                mode_v.set("if")
            elif t0 == "tap_colors":
                mode_v.set("wait" if float(a0.get("timeout", 0) or 0) > 0 else "tap")
            if "x" in a0:
                xy_v.set("%d %d" % scale_xy(a0.get("res"), cur, a0["x"], a0["y"]))
            mf = ttk.LabelFrame(f, text="Làm gì")
            mf.grid(row=r, column=0, columnspan=3, sticky="we", pady=4)
            r += 1
            for txt, val in (("Đúng hết thì bấm (TAP_COLORS, kiểm 1 lần)", "tap"),
                             ("Chờ tới khi đúng hết rồi bấm (WAIT_TAP_COLORS)", "wait"),
                             ("Rẽ nhánh: đúng → chạy a.txt, sai → b.txt (IF_COLORS)", "if")):
                ttk.Radiobutton(mf, text=txt, variable=mode_v, value=val).pack(anchor="w")
            ttk.Label(f, text="Điểm bấm X Y (trống = điểm 1):").grid(row=r, column=0, sticky="w")
            ttk.Entry(f, textvariable=xy_v, width=14).grid(row=r, column=1, sticky="w", padx=4)
            r += 1
            ttk.Label(f, text="Chờ tối đa (giây):").grid(row=r, column=0, sticky="w")
            ttk.Entry(f, textvariable=to_v, width=6).grid(row=r, column=1, sticky="w", padx=4)
            r += 1
            ttk.Checkbutton(f, text="Sai màu / hết giờ → vẫn bấm theo toạ độ (FB)", variable=fb_v).grid(
                row=r, column=0, columnspan=3, sticky="w")
            r += 1
            self._script_row(f, r, "Hết giờ → chạy (tuỳ chọn):", fail_v)
            r += 1
            self._script_row(f, r, "IF: đúng → chạy:", then_v)
            r += 1
            self._script_row(f, r, "IF: sai → chạy:", else_v)
            r += 1

        def close():
            self._pick_cb = None
            self.canvas.delete("pick")
            win.destroy()

        def ok():
            if not pts:
                messagebox.showwarning("Chưa có điểm", "Click ít nhất 1 điểm (nên 3–5) lên ảnh.", parent=win)
                return
            tol = max(0, min(255, self._int(tol_v, 30)))
            res = [self.screen_w, self.screen_h]
            if kind == "screen":
                nm = screen_name(name_v.get())
                if index is None and nm in self._screen_names() and not messagebox.askyesno(
                        "Trùng tên", f"Đã có màn hình «{nm}». Vẫn thêm (dấu hiệu sau sẽ thay dấu hiệu trước)?", parent=win):
                    return
                a = {"type": "screen_def", "name": nm, "tol": tol, "points": [list(p) for p in pts], "res": res}
            else:
                m = mode_v.get()
                if m == "if":
                    if not then_v.get().strip() and not else_v.get().strip():
                        messagebox.showwarning("Thiếu script", "Chọn script chạy khi ĐÚNG và/hoặc khi SAI.", parent=win)
                        return
                    a = {"type": "if_colors", "tol": tol, "points": [list(p) for p in pts],
                         "then": then_v.get().strip(), "else": else_v.get().strip(), "res": res}
                else:
                    try:
                        v = [int(float(q)) for q in xy_v.get().split()]
                        tx, ty = (v[0], v[1]) if len(v) >= 2 else (pts[0][0], pts[0][1])
                    except ValueError:
                        messagebox.showerror("Sai định dạng", "Điểm bấm: 2 số X Y, ví dụ 540 1200", parent=win)
                        return
                    try:
                        to = max(0.0, float(to_v.get() or 0)) if m == "wait" else 0.0
                    except ValueError:
                        to = 10.0
                    if m == "wait" and to <= 0:
                        to = 10.0
                    a = {"type": "tap_colors", "x": tx, "y": ty, "tol": tol, "points": [list(p) for p in pts],
                         "timeout": to, "fallback": bool(fb_v.get()), "fail": fail_v.get().strip() if m == "wait" else "",
                         "res": res}
            close()
            self._put_action(a, index, a0)

        ttk.Button(f, text="✔ OK", command=ok).grid(row=r, column=1, sticky="e", pady=6)
        ttk.Button(f, text="Huỷ", command=close).grid(row=r, column=2, pady=6)
        win.protocol("WM_DELETE_WINDOW", close)
        fill()
        if not pts:
            toggle_pick()

    def add_wait_screen(self, index=None):
        names = self._screen_names()
        if not names:
            messagebox.showwarning("Chưa có màn hình", "Chưa có dấu hiệu màn hình nào.\n"
                                                      "Bấm '🖥 Dấu hiệu màn hình' để tạo trước (đặt ở đầu script).")
            return
        a0 = self.actions[index] if index is not None else {}
        win = tk.Toplevel(self)
        win.title("⏳ Chờ màn hình (WAIT_SCREEN)")
        win.transient(self)
        f = ttk.Frame(win, padding=8)
        f.pack(fill="both", expand=True)
        nm_v = tk.StringVar(value=screen_name(a0.get("name")) if a0 else names[0])
        to_v = tk.StringVar(value=f"{float(a0.get('timeout', 15)):g}")
        fail_v = tk.StringVar(value=a0.get("fail", ""))
        ttk.Label(f, text="Chờ tới màn hình:").grid(row=0, column=0, sticky="w")
        ttk.Combobox(f, textvariable=nm_v, values=names, width=22).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(f, text="Chờ tối đa (giây):").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=to_v, width=6).grid(row=1, column=1, sticky="w", padx=4)
        self._script_row(f, 2, "Hết giờ → chạy (trống = DỪNG):", fail_v)

        def ok():
            try:
                to = max(0.5, float(to_v.get()))
            except ValueError:
                to = 15.0
            win.destroy()
            self._put_action({"type": "wait_screen", "name": screen_name(nm_v.get()), "timeout": to,
                              "fail": fail_v.get().strip()}, index, a0)
        ttk.Button(f, text="✔ OK", command=ok).grid(row=3, column=1, sticky="e", pady=6)
        ttk.Button(f, text="Huỷ", command=win.destroy).grid(row=3, column=2, pady=6)

    def add_screen_switch(self, index=None):
        a0 = self.actions[index] if index is not None else {}
        old = {screen_name(k): v for k, v in (a0.get("map") or [])}
        names = self._screen_names()
        for k in old:
            if k not in names:
                names.append(k)
        if not names:
            messagebox.showwarning("Chưa có màn hình", "Chưa có dấu hiệu màn hình nào.\n"
                                                      "Bấm '🖥 Dấu hiệu màn hình' để tạo vài màn (sảnh, trận, popup...).")
            return
        win = tk.Toplevel(self)
        win.title("🔀 Theo màn hình (SCREEN_SWITCH)")
        win.transient(self)
        f = ttk.Frame(win, padding=8)
        f.pack(fill="both", expand=True)
        ttk.Label(f, foreground="gray", wraplength=520, justify="left",
                  text="Máy đang ở màn hình nào thì chạy script của màn đó (để trống = không xử lý màn đó). "
                       "Không nhận ra màn nào → chạy ELSE (vd 1 script KEY BACK / bấm đóng popup) để tự phục hồi.").grid(
            row=0, column=0, columnspan=3, sticky="w", pady=(0, 4))
        vars_ = []
        for k, nm in enumerate(names):
            v = tk.StringVar(value=old.get(nm, ""))
            vars_.append((nm, v))
            self._script_row(f, k + 1, f"«{nm}» → chạy:", v)
        else_v = tk.StringVar(value=a0.get("else", ""))
        n = len(names) + 1
        self._script_row(f, n, "ELSE (không nhận ra) →", else_v)
        to_v = tk.StringVar(value=f"{float(a0.get('timeout', 10)):g}")
        ttk.Label(f, text="Chờ nhận ra tối đa (giây):").grid(row=n + 1, column=0, sticky="w")
        ttk.Entry(f, textvariable=to_v, width=6).grid(row=n + 1, column=1, sticky="w", padx=4)

        def ok():
            mp = [[nm, v.get().strip()] for nm, v in vars_ if v.get().strip()]
            if not mp:
                messagebox.showwarning("Chưa gán script", "Gán script cho ít nhất 1 màn hình.", parent=win)
                return
            try:
                to = max(0.5, float(to_v.get()))
            except ValueError:
                to = 10.0
            win.destroy()
            self._put_action({"type": "screen_switch", "timeout": to, "map": mp, "else": else_v.get().strip()}, index, a0)
        ttk.Button(f, text="✔ OK", command=ok).grid(row=n + 2, column=1, sticky="e", pady=6)
        ttk.Button(f, text="Huỷ", command=win.destroy).grid(row=n + 2, column=2, pady=6)

    def screen_def_from_image(self):
        """Lệnh ảnh đang chọn → dấu hiệu màn hình bằng ảnh (SCREEN_DEF tên IMG ...)."""
        idx = [i for i in self._sel_actions() if self.actions[i].get("type") in AT_TYPES and self.actions[i].get("path")]
        if not idx:
            self.info_label.config(text="Chọn 1 dòng TAP_IF / WAIT_TAP_IF / IF_IMG_AT có ảnh để làm dấu hiệu màn hình.")
            return
        a = self.actions[idx[0]]
        nm = simpledialog.askstring("🖥 Dấu hiệu màn hình", "Tên màn hình (vd sanh, tran, nhan_thuong):", parent=self)
        if not nm:
            return
        off = a.get("off") or [0, 0]
        d = {"type": "screen_def", "name": screen_name(nm), "path": a["path"],
             "x": a["x"] + off[0], "y": a["y"] + off[1], "radius": a.get("radius", 60),
             "min_score": a.get("min_score", 0.8), "res": a.get("res") or [self.screen_w, self.screen_h],
             "tpl_res": a.get("tpl_res") or a.get("res") or [self.screen_w, self.screen_h]}
        if a.get("edge"):
            d["edge"] = True
        self.actions.insert(0, d)                     # dấu hiệu nên nằm ở đầu script
        self._refresh_list(select=[0])
        self.info_label.config(text=f"Đã thêm SCREEN_DEF «{d['name']}» (ảnh) ở ĐẦU script.")

    def toggle_edge_selected(self):
        idx = self._sel_at()
        if not idx:
            self.info_label.config(text="Chọn các dòng TAP_IF / WAIT_TAP_IF / IF_IMG_AT.")
            return
        on = not all(self.actions[i].get("edge") for i in idx)
        for i in idx:
            if on:
                self.actions[i]["edge"] = True
            else:
                self.actions[i].pop("edge", None)
        self._refresh_list(select=idx)
        self.info_label.config(text=f"✏ So theo đường viền: {'BẬT' if on else 'TẮT'} cho {len(idx)} lệnh "
                                    "(nút đổi màu / nhấp nháy / phát sáng vẫn nhận ra).")

    def set_confirm_selected(self):
        idx = self._sel_at(AT_TYPES + ("tap_colors",))
        if not idx:
            self.info_label.config(text="Chọn các dòng TAP_IF / WAIT_TAP_IF / IF_IMG_AT / nhiều điểm màu.")
            return
        n = simpledialog.askinteger("✔ CONFIRM", "Phải thấy ảnh / màu bao nhiêu khung liên tiếp (~0.1s/khung) mới bấm?\n"
                                    "1 = tắt · 2–3 = chống bấm nhầm hình thoáng qua (hiệu ứng, flash).",
                                    initialvalue=int(self.actions[idx[0]].get("confirm", 2) or 2),
                                    minvalue=1, maxvalue=5, parent=self)
        if n is None:
            return
        for i in idx:
            if n > 1:
                self.actions[i]["confirm"] = n
            else:
                self.actions[i].pop("confirm", None)
        self._refresh_list(select=idx)
        self.info_label.config(text=f"✔ CONFIRM={n} cho {len(idx)} lệnh" if n > 1 else f"Tắt CONFIRM cho {len(idx)} lệnh")

    def set_gone_selected(self):
        idx = self._sel_at(("tap_if", "wait_tap_if", "tap_colors"))
        if not idx:
            self.info_label.config(text="Chọn các dòng TAP_IF / WAIT_TAP_IF / nhiều điểm màu.")
            return
        g = simpledialog.askfloat("👻 GONE", "Bấm xong, nút phải BIẾN MẤT trong bao nhiêu giây?\n"
                                  "Chưa mất → bấm lại 1 lần; vẫn còn → chạy file lỗi (WAIT) hoặc báo cảnh báo.\n0 = tắt.",
                                  initialvalue=float(self.actions[idx[0]].get("gone", 2) or 2),
                                  minvalue=0, maxvalue=60, parent=self)
        if g is None:
            return
        for i in idx:
            if g > 0:
                self.actions[i]["gone"] = round(g, 2)
            else:
                self.actions[i].pop("gone", None)
        self._refresh_list(select=idx)
        self.info_label.config(text=f"👻 GONE={g:g}s cho {len(idx)} lệnh" if g > 0 else f"Tắt GONE cho {len(idx)} lệnh")

    def _top_block_end(self):
        """Vị trí ngay sau khối 'cài đặt' ở đầu script (SCREEN_DEF / ON_FAIL / STATE_*)."""
        k = 0
        for i, q in enumerate(self.actions):
            if q.get("type") in ("screen_def", "on_fail", "state_max", "state_watch"):
                k = i + 1
        return k

    def add_state_max(self, index=None):
        a0 = self.actions[index] if index is not None else {}
        win = tk.Toplevel(self)
        win.title("⏰ Giới hạn thời gian ở 1 màn hình (STATE_MAX)")
        win.transient(self)
        f = ttk.Frame(win, padding=10)
        f.pack(fill="both", expand=True)
        names = self._screen_names() + ["?", "*"]
        ttk.Label(f, text="Màn hình (? = màn hình lạ / popup, * = mọi màn hình còn lại):").grid(row=0, column=0, sticky="w")
        nm_var = tk.StringVar(value=a0.get("name") or (names[0] if names else "?"))
        ttk.Combobox(f, textvariable=nm_var, values=names, width=24).grid(row=0, column=1, sticky="w", padx=4)
        ttk.Label(f, text="Ở quá bao nhiêu giây thì coi là KẸT:").grid(row=1, column=0, sticky="w")
        sec_var = tk.StringVar(value=f"{float(a0.get('sec', 300)):g}")
        ttk.Entry(f, textvariable=sec_var, width=10).grid(row=1, column=1, sticky="w", padx=4)
        w0 = next((q for q in self.actions if q.get("type") == "state_watch"), None)
        ttk.Label(f, text="Tự dò màn hình mỗi (giây, 0 = không dò) — STATE_WATCH:").grid(row=2, column=0, sticky="w")
        wt_var = tk.StringVar(value=f"{float(w0.get('sec', 3)):g}" if w0 else "3")
        ttk.Entry(f, textvariable=wt_var, width=10).grid(row=2, column=1, sticky="w", padx=4)
        ttk.Label(f, foreground="#555", justify="left",
                  text="Gợi ý: sảnh 120 · trận 900 · loading 90 · ? 30 · * 300 — đặt rộng 1,5–2 lần thời gian thật.\n"
                       "Kẹt → chạy 🛟 ON_FAIL rồi chạy lại từ đầu (không có ON_FAIL → dừng máy + báo).").grid(
            row=3, column=0, columnspan=2, sticky="w", pady=(6, 0))

        def ok():
            nm = nm_var.get().strip()
            nm = nm if nm in ("?", "*") else screen_name(nm)
            try:
                sec = float(sec_var.get())
                wt = float(wt_var.get() or 0)
                if sec < 1 or wt < 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Sai số", "Nhập số giây hợp lệ (≥ 1).", parent=win)
                return
            a = {"type": "state_max", "name": nm, "sec": sec}
            ex = next((i for i, q in enumerate(self.actions) if q.get("type") == "state_max"
                       and q.get("name") == nm and i != index), None)
            if index is not None:
                self._put_action(a, index, a0)
            elif ex is not None:
                self._put_action(a, ex, self.actions[ex])       # màn hình này đã có giới hạn → sửa luôn
            else:
                self.actions.insert(self._top_block_end(), a)
            wi = next((i for i, q in enumerate(self.actions) if q.get("type") == "state_watch"), None)
            if wt > 0 and wi is None:
                self.actions.insert(self._top_block_end(), {"type": "state_watch", "sec": max(1.0, wt)})
            elif wt > 0:
                self.actions[wi]["sec"] = max(1.0, wt)
            elif wi is not None:
                del self.actions[wi]
            self._refresh_list()
            self.info_label.config(text=f"⏰ STATE_MAX {nm} {sec:g}s" + (f" · tự dò mỗi {wt:g}s" if wt > 0 else ""))
            win.destroy()
        bf = ttk.Frame(f)
        bf.grid(row=4, column=0, columnspan=2, pady=(8, 0))
        ttk.Button(bf, text="✔ OK", command=ok).pack(side="left", padx=4)
        ttk.Button(bf, text="Huỷ", command=win.destroy).pack(side="left", padx=4)

    def add_on_fail(self, index=None):
        a0 = self.actions[index] if index is not None else {}
        if index is None:
            ex = next((i for i, q in enumerate(self.actions) if q.get("type") == "on_fail"), None)
            if ex is not None:
                index, a0 = ex, self.actions[ex]
        cur = getattr(self, "current_file", None)
        path = filedialog.askopenfilename(
            title="🛟 Script PHỤC HỒI khi lỗi (vd KEY 4 / đóng popup / APP_RESTART)",
            filetypes=[("Script", "*.txt"), ("Tất cả", "*.*")],
            initialdir=os.path.dirname(a0.get("fail", "")) or (os.path.dirname(cur) if cur else None),
            parent=self)
        if not path:
            return
        n = simpledialog.askinteger("🛟 ON_FAIL", "Lỗi liền bao nhiêu lần thì dừng hẳn?\n"
                                    "(chạy trọn 1 vòng không lỗi thì đếm lại từ 0)",
                                    initialvalue=int(a0.get("times", 3)), minvalue=1, maxvalue=50, parent=self)
        if n is None:
            return
        a = {"type": "on_fail", "fail": os.path.abspath(path), "times": n}
        if index is not None:
            self._put_action(a, index, a0)
        else:
            self.actions.insert(0, a)                   # nhánh thoát đặt ở đầu script
            self._refresh_list(select=[0])
            self.info_label.config(text=f"Đã thêm 🛟 ON_FAIL → {os.path.basename(path)} ở ĐẦU script.")

    def add_app_cmd(self, index=None):
        a0 = self.actions[index] if index is not None else {}
        win = tk.Toplevel(self)
        win.title("📱 App / Link")
        win.transient(self)
        f = ttk.Frame(win, padding=8)
        f.pack(fill="both", expand=True)
        labels = {"APP_START": "Mở app (APP_START)", "APP_STOP": "Tắt hẳn app (APP_STOP)",
                  "APP_RESTART": "Tắt rồi mở lại (APP_RESTART)", "ENSURE_APP": "Bị văng thì mở lại (ENSURE_APP)",
                  "OPEN_URL": "Mở link (OPEN_URL)"}
        op_v = tk.StringVar(value=labels.get(a0.get("op", "ENSURE_APP"), labels["ENSURE_APP"]))
        arg_v = tk.StringVar(value=a0.get("pkg", load_config().get("last_pkg", "")))
        wait_v = tk.StringVar(value=f"{float(a0.get('wait', 8)):g}")
        ttk.Label(f, text="Làm gì:").grid(row=0, column=0, sticky="w")
        ttk.Combobox(f, textvariable=op_v, values=list(labels.values()), state="readonly", width=34).grid(
            row=0, column=1, columnspan=2, sticky="w", padx=4)
        ttk.Label(f, text="Gói app / link:").grid(row=1, column=0, sticky="w")
        ttk.Entry(f, textvariable=arg_v, width=36).grid(row=1, column=1, sticky="w", padx=4)

        def grab_fg():
            if not self.serial:
                messagebox.showwarning("Chưa chọn máy", "Chọn máy trước.", parent=win)
                return
            serial = self.serial

            def work():
                pkg = foreground_pkg(lambda args: (adb(serial, *args, timeout=15).stdout or ""))
                self.after(0, lambda: arg_v.set(pkg) if pkg else messagebox.showwarning(
                    "Không đọc được", "Không đọc được app đang mở trên máy.", parent=win))
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(f, text="📥 Lấy app đang mở trên máy", command=grab_fg).grid(row=1, column=2, padx=2)
        ttk.Label(f, text="Chờ game load (giây):").grid(row=2, column=0, sticky="w")
        ttk.Entry(f, textvariable=wait_v, width=6).grid(row=2, column=1, sticky="w", padx=4)
        ttk.Label(f, foreground="gray", text="(chỉ dùng cho 'Tắt rồi mở lại' và 'Bị văng thì mở lại')").grid(
            row=3, column=0, columnspan=3, sticky="w")

        def ok():
            op = next(k for k, v in labels.items() if v == op_v.get())
            arg = arg_v.get().strip()
            if op == "OPEN_URL":
                if not arg or " " in arg:
                    messagebox.showwarning("Sai link", "Nhập 1 đường link, không có dấu cách.", parent=win)
                    return
            elif not PKG_RE.match(arg):
                messagebox.showwarning("Sai tên gói", "Tên gói app dạng com.abc.game\n"
                                                      "(mở game trên máy rồi bấm '📥 Lấy app đang mở').", parent=win)
                return
            a = {"type": "app", "op": op, "pkg": arg}
            if op in ("APP_RESTART", "ENSURE_APP"):
                try:
                    a["wait"] = max(0.0, float(wait_v.get()))
                except ValueError:
                    a["wait"] = 8.0
            if op != "OPEN_URL":
                c_ = load_config()
                c_["last_pkg"] = arg
                save_config(c_)
            win.destroy()
            self._put_action(a, index, a0)
        ttk.Button(f, text="✔ OK", command=ok).grid(row=4, column=1, sticky="e", pady=6)
        ttk.Button(f, text="Huỷ", command=win.destroy).grid(row=4, column=2, pady=6)

    def add_pinch(self, index=None):
        a0 = self.actions[index] if index is not None else {}
        cur = (self.screen_w or 1080, self.screen_h or 2220)
        if a0:
            cx, cy = scale_xy(a0.get("res"), cur, a0["x"], a0["y"])
        else:
            cx, cy = cur[0] // 2, cur[1] // 2
        win = tk.Toplevel(self)
        win.title("🤏 Chạm 2 ngón (PINCH)")
        win.transient(self)
        f = ttk.Frame(win, padding=8)
        f.pack(fill="both", expand=True)
        xy_v = tk.StringVar(value=f"{cx} {cy}")
        d1_v = tk.StringVar(value=str(a0.get("d1", 200)))
        d2_v = tk.StringVar(value=str(a0.get("d2", 600)))
        ms_v = tk.StringVar(value=str(a0.get("ms", 500)))
        ang_v = tk.StringVar(value=str(a0.get("angle", 0)))
        rows = (("Tâm X Y:", xy_v, 14), ("Khoảng cách 2 ngón lúc đầu (px):", d1_v, 6),
                ("Khoảng cách 2 ngón lúc cuối (px):", d2_v, 6), ("Thời gian (ms):", ms_v, 6),
                ("Góc (0 = ngang, 90 = dọc):", ang_v, 6))
        for k, (lbl, var, w_) in enumerate(rows):
            ttk.Label(f, text=lbl).grid(row=k, column=0, sticky="w")
            ttk.Entry(f, textvariable=var, width=w_).grid(row=k, column=1, sticky="w", padx=4)

        def pick_center():
            if self.original_img is None:
                return
            self.mode.set("tap")

            def cb(x, y):
                xy_v.set(f"{x} {y}")
                self._pick_cb = None
                self._draw_picks([[x, y, "FF00FF"]])
            self._pick_cb = cb
            self.info_label.config(text="🤏 Click tâm phóng to / thu nhỏ lên ảnh.")
        ttk.Button(f, text="🎯 Chọn tâm trên ảnh", command=pick_center).grid(row=0, column=2, padx=2)
        pf = ttk.Frame(f)
        pf.grid(row=len(rows), column=0, columnspan=3, sticky="w", pady=4)
        ttk.Button(pf, text="🔍+ Phóng to", command=lambda: (d1_v.set("200"), d2_v.set("600"))).pack(side="left", padx=2)
        ttk.Button(pf, text="🔍− Thu nhỏ", command=lambda: (d1_v.set("600"), d2_v.set("200"))).pack(side="left", padx=2)

        def read():
            try:
                v = [int(float(q)) for q in xy_v.get().split()]
                return {"type": "pinch", "x": v[0], "y": v[1], "d1": max(20, int(float(d1_v.get()))),
                        "d2": max(20, int(float(d2_v.get()))), "ms": max(100, int(float(ms_v.get()))),
                        "angle": int(float(ang_v.get() or 0)) % 180, "res": [self.screen_w, self.screen_h]}
            except (ValueError, IndexError):
                messagebox.showerror("Sai định dạng", "Tâm: 2 số X Y; các ô còn lại là số.", parent=win)
                return None

        def try_now():
            a = read()
            if not a or not self.serial:
                return
            serial = self.serial

            def work():
                ok_, how = do_pinch(serial, lambda args: (adb(serial, *args, timeout=25).stdout or ""),
                                    scrcpy_link(serial, 0.5), globals().get("_SL") if SCRCPY_OK else None,
                                    a["x"], a["y"], a["d1"], a["d2"], a["ms"], a["angle"])
                self.after(0, lambda: self.info_label.config(
                    text=f"🤏 PINCH: {'OK qua ' + how if ok_ else 'LỖI ' + how}"))
                self.after(int(a["ms"]) + 400, lambda: self.capture_screen(silent=True))
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(pf, text="▶ Thử ngay trên máy", command=try_now).pack(side="left", padx=8)

        def close():
            self._pick_cb = None
            self.canvas.delete("pick")
            win.destroy()

        def ok():
            a = read()
            if not a:
                return
            close()
            self._put_action(a, index, a0)
        ttk.Button(f, text="✔ OK", command=ok).grid(row=len(rows) + 1, column=1, sticky="e", pady=6)
        ttk.Button(f, text="Huỷ", command=close).grid(row=len(rows) + 1, column=2, pady=6)
        win.protocol("WM_DELETE_WINDOW", close)

    # ---------- chạy thử các lệnh mới ----------
    def _colors_check(self, a, pts, tol, serial, screen):
        """Mọi điểm [x, y, màu] (toạ độ script) đều đúng màu trên 1 khung hình? → (đúng?, lệch lớn nhất, điểm sai)."""
        img = grab_screen(serial, fast=True, live=True)
        if img is None:
            return False, 999, "không chụp được màn hình"
        k = img.size[0] / float(screen[0]) if screen and screen[0] else 1.0
        worst, bad = 0, []
        for p in pts:
            x, y = to_device(a, p[0], p[1], screen, serial, self._calib_on)
            rgb = avg_color(img, min(int(x * k), img.size[0] - 1), min(int(y * k), img.size[1] - 1))
            d = color_diff(rgb, p[2])
            worst = max(worst, d)
            if d > tol:
                bad.append(f"({p[0]},{p[1]}) đang #{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X} cần #{p[2]}")
        return not bad, worst, "; ".join(bad[:3])

    def _scr_defs(self):
        d = getattr(self._tls, "screens", None)
        if d is None:
            d = self._tls.screens = {}
        return d

    def _find_screen_def(self, name):
        nm = screen_name(name)
        d = self._scr_defs().get(nm)
        if d is None:                                   # chạy thử 1 dòng: lấy SCREEN_DEF trong script đang mở
            for a in self.actions:
                if a.get("type") == "screen_def" and screen_name(a.get("name")) == nm:
                    d = a
        return d

    def _screen_is(self, d, serial, screen):
        if d.get("path"):
            self._tls.quiet = True
            try:
                hit = self._find_near(d, serial, screen, 0, frames=1)
            finally:
                self._tls.quiet = False
            return bool(hit), f"điểm ảnh {getattr(self._tls, 'last_best', 0.0):.3f}"
        ok, worst, bad = self._colors_check(d, d.get("points") or [], int(d.get("tol", 30)), serial, screen)
        return ok, (bad or f"lệch {worst}")

    def _state_to(self, new, why="", serial=None):
        """Log rõ mỗi lần đổi màn hình: 'sanh → tran', '? → ELSE'. Nhớ lúc vào màn hình (cho STATE_MAX)."""
        st = self.__dict__.setdefault("_states", {})
        old = (st.get(serial) or (None, 0))[0]
        if old != new:
            st[serial] = (new, time.time())
            self._log(f"🔀 STATE {old or 'bắt đầu'} → {new}" + (f" ({why})" if why else ""))

    def _state_watchdog(self, acts, serial, screen, ctl):
        """Chạy thử: STATE_MAX / STATE_WATCH giống toolclick — kẹt quá lâu → dừng lượt chạy (rồi ON_FAIL phục hồi)."""
        lims, watch = {}, 0.0
        for q in acts:
            if q.get("type") == "state_max":
                lims[q.get("name")] = float(q.get("sec", 300))
            elif q.get("type") == "state_watch":
                watch = float(q.get("sec", 3))
        if not lims:
            return
        defs = [q for q in acts if q.get("type") == "screen_def"]
        last = 0.0
        if ctl.get("sink"):
            self._tls.sink = ctl["sink"]                    # Nhiều máy: log vào đúng cửa sổ / đúng máy
        while ctl["on"]:
            time.sleep(0.3)
            if ctl["pause"] or self._test_stop.is_set():
                continue
            if watch and defs and time.time() - last >= watch:
                last = time.time()
                hit = None
                for d in defs:
                    try:
                        if self._screen_is(d, serial, screen)[0]:
                            hit = screen_name(d.get("name"))
                            break
                    except Exception:
                        pass
                if ctl["pause"] or self._test_stop.is_set():
                    continue
                self._state_to(hit or "?", "" if hit else "không khớp màn hình nào", serial)
            cur, t0 = self.__dict__.get("_states", {}).get(serial) or (None, 0)
            lim = lims.get(cur, lims.get("*")) if cur else None
            if lim and time.time() - t0 > lim:
                why = f"⏰ Kẹt ở «{cur}» {time.time() - t0:.0f}s > giới hạn {lim:g}s"
                if ctl.get("multi"):
                    if not ctl.get("kick"):
                        self._log(why)
                        ctl["kick"] = why
                    continue
                self._log(why)
                self._test_err = (None, why)
                self._test_stop.set()

    def _exec_new(self, a, serial, screen, depth, sh, XY):
        """Chạy thử TAP_COLORS / IF_COLORS / SCREEN_* / APP_* / PINCH (giống toolclick)."""
        t = a.get("type")
        b = os.path.basename

        def run_(args):
            return adb(serial, *args, timeout=25).stdout or ""
        if t in ("tap_colors", "if_colors"):
            tol, pts = int(a.get("tol", 30)), a.get("points") or []
            if not pts:
                return "thiếu điểm màu"
            to = float(a.get("timeout", 0) or 0) if t == "tap_colors" else 0.0
            end = time.time() + to
            n_c = int(a.get("confirm", 1) or 1) if t == "tap_colors" else 1
            while True:
                ok, worst, bad = self._colors_check(a, pts, tol, serial, screen)
                for _ in range(n_c - 1 if ok else 0):       # CONFIRM: giữ đúng màu vài khung
                    self._sleep(0.1)
                    if not self._colors_check(a, pts, tol, serial, screen)[0]:
                        ok, bad = False, "chỉ thoáng qua"
                        break
                if ok or self._test_stop.is_set() or time.time() >= end:
                    break
                self._sleep(0.15)
            if t == "if_colors":
                tgt = a.get("then") if ok else a.get("else")
                self._log(f"IF_COLORS {'ĐÚNG' if ok else 'KHÔNG đúng'} {len(pts)} điểm" + ("" if ok else f" ({bad})")
                          + (f" → {b(tgt)}" if tgt else ""))
                self._run_script(tgt, serial, screen, depth)
                return None
            x, y = XY(a["x"], a["y"])
            if ok:
                self._log(f"{len(pts)} điểm đúng màu (lệch ≤ {worst}) → tap ({x},{y})")
                sh("input", "tap", x, y)
                return self._wait_gone(a, serial, screen, depth, sh, x, y,
                                       lambda: self._colors_check(a, pts, tol, serial, screen)[0])
            if self._test_stop.is_set():
                return None
            msg = f"{len(pts)} điểm chưa đúng màu ±{tol}: {bad}"
            if a.get("fallback"):
                sh("input", "tap", x, y)
                return f"~{msg} → đã bấm theo toạ độ"
            if to > 0 and a.get("fail"):
                self._log(msg + f" → chạy {b(a['fail'])}")
                self._run_script(a["fail"], serial, screen, depth)
                return None
            return (f"chờ {to:g}s — " + msg) if to > 0 else "~" + msg + " (bỏ qua)"
        if t == "screen_def":
            nm = screen_name(a.get("name"))
            self._scr_defs()[nm] = a
            self._log(f"Nhớ màn hình «{nm}»")
            return None
        if t == "wait_screen":
            nm = screen_name(a.get("name"))
            d = self._find_screen_def(nm)
            if d is None:
                return f"~chưa có SCREEN_DEF «{nm}» → bỏ qua"
            to = float(a.get("timeout", 10))
            end, note = time.time() + to, ""
            while True:
                ok, note = self._screen_is(d, serial, screen)
                if ok:
                    self._log(f"Đã ở màn hình «{nm}»")
                    self._state_to(nm, serial=serial)
                    return None
                if self._test_stop.is_set():
                    return None
                if time.time() >= end:
                    break
                self._sleep(0.2)
            msg = f"chờ {to:g}s chưa thấy màn hình «{nm}» ({note})"
            if a.get("fail"):
                self._log(msg + f" → chạy {b(a['fail'])}")
                self._run_script(a["fail"], serial, screen, depth)
                return None
            return msg
        if t == "screen_switch":
            mp = [(screen_name(k), v) for k, v in (a.get("map") or []) if v]
            end, hit = time.time() + float(a.get("timeout", 10)), None
            while not self._test_stop.is_set():
                for nm, path in mp:
                    d = self._find_screen_def(nm)
                    if d is not None and self._screen_is(d, serial, screen)[0]:
                        hit = (nm, path)
                        break
                if hit or time.time() >= end:
                    break
                self._sleep(0.2)
            if hit:
                self._state_to(hit[0], serial=serial)
                self._log(f"Đang ở «{hit[0]}» → chạy {b(hit[1])}")
                self._run_script(hit[1], serial, screen, depth)
            elif self._test_stop.is_set():
                return None
            elif a.get("else"):
                self._state_to("?", f"lạ → {b(a['else'])}", serial)
                self._log(f"Không nhận ra màn hình nào → chạy ELSE {b(a['else'])}")
                self._run_script(a["else"], serial, screen, depth)
            else:
                return "~không nhận ra màn hình nào (không có ELSE) → chạy tiếp"
            return None
        if t == "app":
            op, arg = a.get("op", "APP_START"), a.get("pkg", "")
            if op != "OPEN_URL" and not PKG_RE.match(arg):
                return f"'{arg}' không phải tên gói app"
            if op == "ENSURE_APP":
                fg = foreground_pkg(run_)
                if fg == arg:
                    self._log(f"ENSURE_APP: {arg} đang mở → bỏ qua")
                    return None
                run_(["shell", app_shell("APP_START", arg)])
                self._log(f"ENSURE_APP: đang ở '{fg or '?'}' → mở lại {arg}")
                self._sleep(float(a.get("wait", 8)))
            elif op == "APP_RESTART":
                run_(["shell", app_shell("APP_STOP", arg)])
                self._sleep(1.0)
                run_(["shell", app_shell("APP_START", arg)])
                self._sleep(float(a.get("wait", 8)))
            else:
                out = run_(["shell", app_shell(op, arg)])
                if any(w in out.lower() for w in ("error", "no activities found", "exception")):
                    return f"{op} lỗi: {out.strip()[:80]}"
            return None
        if t == "pinch":
            x, y = XY(a["x"], a["y"])
            res = a.get("res") or screen
            k = screen[0] / float(res[0]) if res and res[0] and screen and screen[0] else 1.0
            ok, how = do_pinch(serial, run_, scrcpy_link(serial, 0.5), globals().get("_SL") if SCRCPY_OK else None,
                               x, y, float(a.get("d1", 200)) * k, float(a.get("d2", 600)) * k,
                               int(a.get("ms", 500)), float(a.get("angle", 0)))
            self._log(f"PINCH ({x},{y}): " + (f"OK qua {how}" if ok else f"LỖI {how}"))
            return None if ok else f"PINCH lỗi: {how}"
        return None

    def toggle_still_selected(self):
        idx = self._sel_at()
        if not idx:
            self.info_label.config(text="Chọn các dòng TAP_IF / WAIT_TAP_IF / IF_IMG_AT.")
            return
        on = not all(self.actions[i].get("still") for i in idx)
        for i in idx:
            if on:
                self.actions[i]["still"] = True
            else:
                self.actions[i].pop("still", None)
        self._refresh_list(select=idx)
        self.info_label.config(text=f"⏸ Chờ đứng yên rồi mới tìm: {'BẬT' if on else 'TẮT'} cho {len(idx)} lệnh.")

    def toggle_lead_selected(self):
        idx = self._sel_at(("tap_if", "wait_tap_if", "tap_motion"))
        if not idx:
            self.info_label.config(text="Chọn các dòng TAP_IF / WAIT_TAP_IF / TAP_MOTION.")
            return
        if all(self.actions[i].get("lead") for i in idx):
            for i in idx:
                self.actions[i]["lead"] = 0
            self._refresh_list(select=idx)
            self.info_label.config(text=f"🏃 Tắt bấm đón đầu cho {len(idx)} lệnh.")
            return
        ms = simpledialog.askinteger("🏃 Bấm đón đầu", "Bấm trước bao nhiêu mili-giây?\n"
                                     "(thời gian từ lúc chụp tới lúc lệnh bấm tới máy, thường 150–300)",
                                     initialvalue=200, minvalue=0, maxvalue=2000)
        if not ms:
            return
        for i in idx:
            self.actions[i]["lead"] = ms
            self.actions[i]["exact"] = False if self.actions[i].get("type") != "tap_motion" else self.actions[i].get("exact")
        self._refresh_list(select=idx)
        self.info_label.config(text=f"🏃 Bấm đón đầu {ms}ms cho {len(idx)} lệnh (lệnh ảnh sẽ bấm theo chỗ thấy ảnh, không theo XY).")

    def add_wait_still(self):
        sec = simpledialog.askfloat("⏸ Chờ đứng yên", "Chờ cả màn hình hết chuyển động, tối đa bao nhiêu giây?\n"
                                    "(hết giờ vẫn chạy tiếp — dùng sau chuyển cảnh / hiệu ứng nhận thưởng thay SLEEP)",
                                    initialvalue=5, minvalue=0.5, maxvalue=600)
        if not sec:
            return
        self._add_action({"type": "wait_still", "x": 0, "y": 0, "radius": 0, "timeout": sec, "thr": 0.1})
        self.info_label.config(text=f"Đã thêm WAIT_STILL cả màn hình ≤{sec:g}s. Muốn chỉ chờ 1 vùng: bấm Sửa dòng này.")

    def _add_tap_motion(self, x, y):
        s = simpledialog.askstring("🏃 VẬT ĐỘNG → bấm",
                                   f"Vùng tìm quanh ({x},{y}).\nNhập: bán_kính giây_chờ đón_đầu_ms diện_tích_tối_thiểu\n"
                                   "VD: 200 5 200 150  (bán kính px, chờ 5s, bấm trước 200ms, vật ≥150px²)",
                                   initialvalue="200 5 200 150")
        if not s:
            return
        try:
            v = [float(q) for q in s.split()]
            act = {"type": "tap_motion", "x": x, "y": y, "radius": int(v[0]), "timeout": v[1] if len(v) > 1 else 5.0,
                   "lead": int(v[2]) if len(v) > 2 else 200, "area": int(v[3]) if len(v) > 3 else 150,
                   "fallback": False}
        except Exception:
            messagebox.showerror("Sai định dạng", "VD: 200 5 200 150")
            return
        self._add_action(act)
        self.info_label.config(text=f"Đã thêm TAP_MOTION quanh ({x},{y}) r{act['radius']} — chạy thử để xem nó bấm vào đâu.")

    def tap_to_color_selected(self):
        """Chuột phải: đổi dòng TAP đang chọn thành 'đúng màu → bấm' (lấy màu ở ảnh màn hình hiện tại)."""
        idx = self._sel_actions()
        taps = [i for i in idx if self.actions[i].get("type") in ("tap", "tap_if", "wait_tap_if", "tap_color")]
        if len(taps) != 1:
            messagebox.showinfo("MÀU → bấm", "Chọn đúng 1 dòng TAP (màn hình máy đang ở đúng cảnh của lệnh đó).")
            return
        a = self.actions[taps[0]]
        x, y = int(a["x"]), int(a["y"])
        res = a.get("res")
        if res and list(res) != [self.screen_w, self.screen_h]:
            x, y = scale_xy(res, (self.screen_w, self.screen_h), x, y)
        self._add_tap_color(x, y, replace_index=taps[0])

    def _add_pixel_if(self, x, y):
        r, g, b = self.original_img.getpixel((x, y))[:3]
        color = f"{r:02X}{g:02X}{b:02X}"
        tol = simpledialog.askinteger("PIXEL_IF", f"Màu tại ({x},{y}) = #{color}\n\n"
                                      "Độ lệch màu cho phép mỗi kênh R/G/B (0–255):",
                                      initialvalue=20, minvalue=0, maxvalue=255)
        if tol is None:
            return
        then_s = filedialog.askopenfilename(title=f"Nếu ĐÚNG màu #{color} → chạy script nào?",
                                            filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not then_s:
            return
        else_s = filedialog.askopenfilename(title="Nếu KHÔNG đúng màu → chạy script nào? (Cancel = bỏ qua)",
                                            filetypes=[("Text", "*.txt"), ("All", "*.*")])
        self._add_action({"type": "pixel_if", "x": x, "y": y, "color": color, "tol": tol,
                          "then": os.path.abspath(then_s),
                          "else": os.path.abspath(else_s) if else_s else ""})
        self.info_label.config(text=f"Đã thêm PIXEL_IF ({x},{y}) #{color} — cần toolclick hỗ trợ lệnh này")

    # ------------------------------------------------------------------
    # Danh sách lệnh
    # ------------------------------------------------------------------
    def _add_action(self, act, refresh=True):
        if act.get("type") in COORD_TYPES and "res" not in act:
            act["res"] = [self.screen_w, self.screen_h]
        # Đang chọn 1 dòng (và không đang ghi) → chèn NGAY DƯỚI dòng đó; không chọn gì → thêm cuối danh sách
        at = len(self.actions)
        chain = getattr(self, "_chain_at", None)
        if chain is not None and chain <= len(self.actions):
            at = chain                                     # nhiều lệnh thêm liền nhau → giữ đúng thứ tự
        elif not self._recording:
            try:
                sel = self._sel_actions()
            except Exception:
                sel = []
            if sel:
                at = max(sel) + 1
        new = [act]
        c = getattr(self, "_rs_auto", None)
        if c is None:
            cf = load_config()
            c = self._rs_auto = (bool(cf.get("rs_auto", False)), float(cf.get("rs_ins_a", 0.5)), float(cf.get("rs_ins_b", 2.0)))
        if act.get("type") == "sleep" and c[0]:      # tự thêm chờ ngẫu nhiên ngay dưới SLEEP mới
            new.append({"type": "wait_r", "min": c[1], "max": c[2]})
        self.actions[at:at] = new
        self._chain_at = None if refresh else at + len(new)
        if refresh:
            if at < len(self.actions) - len(new):
                self._refresh_list(select=[at + len(new) - 1])      # chọn dòng mới → thêm tiếp sẽ nối ngay sau
                self.info_label.config(text=f"Đã chèn vào dòng #{at + 1}")
            else:
                self._refresh_list()
                self.actions_list.see("end")

    def _sel_actions(self):
        return [self._view_map[i] for i in self.actions_list.curselection() if i < len(self._view_map)]

    def _select_actions(self, indices):
        lb = self.actions_list
        lb.selection_clear(0, "end")
        last = None
        for idx in indices:
            if idx in self._view_map:
                pos = self._view_map.index(idx)
                lb.selection_set(pos)
                last = pos
        if last is not None:
            lb.see(last)
        self._redraw_markers()

    def _filtering(self):
        return bool(self.search_var.get().strip())

    def _hover_help(self, row_text):
        """Chú thích cho dòng đang rê chuột (kể cả dòng đã đặt tên riêng)."""
        m = re.match(r"\s*(\d+)\.", row_text)
        try:
            a = self.actions[int(m.group(1)) - 1] if m else None
        except (IndexError, ValueError):
            a = None
        txt = cmd_help_for(describe_action(a)) if a else ""
        return txt or cmd_help_for(row_text)

    def _action_text(self, i, a, depth=0):
        custom = (a.get("name") or "").strip()
        note = (a.get("note") or "").strip()
        note_str = f"  // {note}" if note else ""
        head = f"{i + 1:02d}. {'   ' * depth}"
        if custom:
            return f"{head}[{custom}]{note_str}"
        res_str = ""
        res = a.get("res")
        if res and a.get("type") in COORD_TYPES and (res[0], res[1]) != (self.screen_w, self.screen_h):
            res_str = f"  @{res[0]}x{res[1]}"
        return head + describe_action(a) + res_str + note_str

    def _refresh_list(self, select=None):
        self._chain_at = None
        lb = self.actions_list
        kw = self.search_var.get().strip().lower()
        top = lb.yview()[0]
        lb.delete(0, "end")
        self._view_map = []
        depth = 0
        colors = {"note": "#888888", "loop": "#1f6feb", "end_loop": "#1f6feb",
                  "label": "#8e44ad", "goto": "#8e44ad", "raw": "#c0392b"}
        for i, a in enumerate(self.actions):
            t = a.get("type")
            if t == "end_loop":
                depth = max(0, depth - 1)
            text = self._action_text(i, a, depth)
            if t == "loop":
                depth += 1
            if kw and kw not in text.lower():
                continue
            lb.insert("end", text)
            if t in colors:
                lb.itemconfig("end", fg=colors[t])
            self._view_map.append(i)
        lb.yview_moveto(top)
        self._apply_run_marks()
        if select is not None:
            self._select_actions(select)
        self.count_var.set(f"{len(self.actions)} lệnh" + (f" (hiện {len(self._view_map)})" if kw else ""))
        self._record_history()
        self._redraw_markers()
        if self._compare is not None and self._compare.winfo_exists():
            self._compare.redraw()

    # ------------------------------------------------------------------
    # Undo / Redo
    # ------------------------------------------------------------------
    def _record_history(self):
        if self._suppress_hist:
            return
        s = json.dumps(self.actions, ensure_ascii=False)
        if s == self._history[self._hist_pos]:
            return
        try:                                   # thêm / xoá / dời dòng → màu chạy thử cũ không còn đúng dòng
            if len(json.loads(self._history[self._hist_pos])) != len(self.actions) and self._run_marks:
                self._run_marks = {}
        except Exception:
            pass
        self._schedule_auto_sync()
        del self._history[self._hist_pos + 1:]
        self._history.append(s)
        if len(self._history) > 200:
            self._history.pop(0)
        self._hist_pos = len(self._history) - 1

    def undo(self):
        if self._hist_pos <= 0:
            self.info_label.config(text="Không còn gì để hoàn tác.")
            return
        self._hist_pos -= 1
        self.actions = json.loads(self._history[self._hist_pos])
        self._refresh_list()
        self.info_label.config(text=f"Đã hoàn tác ({len(self.actions)} lệnh).")

    def redo(self):
        if self._hist_pos >= len(self._history) - 1:
            self.info_label.config(text="Không còn gì để làm lại.")
            return
        self._hist_pos += 1
        self.actions = json.loads(self._history[self._hist_pos])
        self._refresh_list()
        self.info_label.config(text=f"Đã làm lại ({len(self.actions)} lệnh).")

    # ------------------------------------------------------------------
    # Kéo-thả sắp xếp
    # ------------------------------------------------------------------
    def _drag_press(self, event):
        self._drag_from = None
        self._drag_moved = False
        if self._filtering() or (event.state & 0x0005):  # đang lọc, hoặc giữ Shift/Ctrl để chọn nhiều
            return
        idx = self.actions_list.nearest(event.y)
        if 0 <= idx < len(self._view_map):
            self._drag_from = idx

    def _drag_motion(self, event):
        if self._drag_from is None:
            return
        to = self.actions_list.nearest(event.y)
        if to < 0 or to >= len(self._view_map) or to == self._drag_from:
            return "break" if self._drag_moved else None
        a = self.actions.pop(self._drag_from)
        self.actions.insert(to, a)
        self._drag_from = to
        self._drag_moved = True
        self._suppress_hist = True
        self._refresh_list(select=[to])
        self._suppress_hist = False
        return "break"

    def _drag_release(self, event):
        if self._drag_moved:
            self._record_history()
            self.info_label.config(text="Đã di chuyển lệnh.")
        self._drag_from = None
        self._drag_moved = False

    # ------------------------------------------------------------------
    # Thêm lệnh
    # ------------------------------------------------------------------
    def add_tap_manual(self):
        x = simpledialog.askinteger("TAP thủ công", "Nhập X:", minvalue=0, maxvalue=9999)
        if x is None:
            return
        y = simpledialog.askinteger("TAP thủ công", "Nhập Y:", minvalue=0, maxvalue=9999)
        if y is None:
            return
        self._add_action({"type": "tap", "x": x, "y": y, "note": "manual"})
        self.info_label.config(text=f"Đã thêm TAP thủ công ({x},{y})")

    def add_sleep(self):
        ms = simpledialog.askinteger("SLEEP", "Nhập thời gian chờ (ms):", initialvalue=1000, minvalue=1)
        if ms:
            self._add_action({"type": "sleep", "ms": ms})

    def add_wait_r(self):
        mn = simpledialog.askfloat("WAIT random", "Min giây:", initialvalue=0.5, minvalue=0.1)
        if mn is None:
            return
        mx = simpledialog.askfloat("WAIT random", "Max giây:", initialvalue=max(1.5, mn), minvalue=mn)
        if mx:
            self._add_action({"type": "wait_r", "min": mn, "max": mx})

    def bulk_edit_sleeps(self):
        """Sửa 1 lần nhiều dòng SLEEP (và WAIT_R_S nếu muốn): đặt bằng, nhân, cộng/trừ, giới hạn."""
        sel = self._sel_actions()
        pool = sel if sel else list(range(len(self.actions)))
        n_sleep = sum(1 for i in pool if self.actions[i].get("type") == "sleep")
        n_wr = sum(1 for i in pool if self.actions[i].get("type") == "wait_r")
        if not n_sleep and not n_wr:
            messagebox.showinfo("Sửa SLEEP", "Không có dòng SLEEP / WAIT_R_S nào trong các dòng đang chọn.")
            return
        cfg = load_config()
        win = tk.Toplevel(self)
        win.title("✏ Sửa SLEEP hàng loạt")
        win.transient(self)
        win.resizable(False, False)
        ttk.Label(win, text=f"{n_sleep} dòng SLEEP, {n_wr} dòng WAIT_R_S "
                            + ("trong các dòng đang chọn" if sel else "trong CẢ script (chưa chọn dòng nào)"),
                  font=("Segoe UI", 9, "bold")).grid(row=0, column=0, columnspan=4, sticky="w", padx=10, pady=(10, 4))
        mode = tk.StringVar(value=cfg.get("bs_mode", "set"))
        v_set = tk.StringVar(value=str(cfg.get("bs_set", 1000)))
        v_mul = tk.StringVar(value=str(cfg.get("bs_mul", 0.8)))
        v_add = tk.StringVar(value=str(cfg.get("bs_add", -200)))
        v_lo = tk.StringVar(value=str(cfg.get("bs_lo", 300)))
        v_hi = tk.StringVar(value=str(cfg.get("bs_hi", 5000)))
        rows = (("set", "Đặt tất cả bằng (ms):", v_set, "vd 1000 → mọi SLEEP = 1000ms"),
                ("mul", "Nhân với:", v_mul, "vd 0.5 = nhanh gấp đôi · 1.5 = chậm hơn 50%"),
                ("add", "Cộng / trừ (ms):", v_add, "vd -500 bớt 0.5 giây · 1000 thêm 1 giây (tối thiểu 50ms)"))
        r = 1
        for val, text, var, hint in rows:
            ttk.Radiobutton(win, text=text, variable=mode, value=val).grid(row=r, column=0, sticky="w", padx=10)
            ttk.Entry(win, textvariable=var, width=8).grid(row=r, column=1, sticky="w")
            ttk.Label(win, text=hint, foreground="gray").grid(row=r, column=2, columnspan=2, sticky="w", padx=6)
            r += 1
        ttk.Radiobutton(win, text="Giới hạn trong khoảng (ms):", variable=mode, value="clamp").grid(row=r, column=0, sticky="w", padx=10)
        ttk.Entry(win, textvariable=v_lo, width=8).grid(row=r, column=1, sticky="w")
        ttk.Label(win, text="đến").grid(row=r, column=2, sticky="w", padx=4)
        ttk.Entry(win, textvariable=v_hi, width=8).grid(row=r, column=3, sticky="w")
        r += 1
        ttk.Label(win, text="(ngắn hơn → kéo lên, dài hơn → cắt xuống)", foreground="gray").grid(row=r, column=0, columnspan=4, sticky="w", padx=30)
        r += 1
        f_lo = tk.StringVar(value=str(cfg.get("bs_f_lo", 0)))
        f_hi = tk.StringVar(value=str(cfg.get("bs_f_hi", 0)))
        ttk.Label(win, text="Chỉ sửa SLEEP từ (ms):").grid(row=r, column=0, sticky="w", padx=10, pady=(6, 0))
        ttk.Entry(win, textvariable=f_lo, width=8).grid(row=r, column=1, sticky="w", pady=(6, 0))
        ttk.Label(win, text="đến").grid(row=r, column=2, sticky="w", padx=4, pady=(6, 0))
        ttk.Entry(win, textvariable=f_hi, width=8).grid(row=r, column=3, sticky="w", pady=(6, 0))
        r += 1
        ttk.Label(win, text="(0 = không giới hạn · vd từ 1000 đến 0 = chỉ sửa SLEEP dài, chừa SLEEP 300 sau lệnh ảnh)",
                  foreground="gray").grid(row=r, column=0, columnspan=4, sticky="w", padx=30)
        r += 1
        # chọn nhanh 1 giá trị đang có trong script (vd chỉ sửa các SLEEP đúng 300ms)
        cnt = collections.Counter(int(self.actions[i].get("ms", 0)) for i in pool if self.actions[i].get("type") == "sleep")
        vals = ["Tất cả"] + [f"{ms}ms ({k} dòng)" for ms, k in sorted(cnt.items(), key=lambda t: (-t[1], t[0]))]
        ttk.Label(win, text="Chỉ sửa SLEEP đúng bằng:").grid(row=r, column=0, sticky="w", padx=10, pady=(4, 0))
        pick = ttk.Combobox(win, values=vals, state="readonly", width=22)
        pick.set("Tất cả" if not (num0 := cfg.get("bs_f_lo", 0)) or num0 != cfg.get("bs_f_hi", 0)
                 else next((v for v in vals if v.startswith(f"{int(num0)}ms")), "Tất cả"))
        pick.grid(row=r, column=1, columnspan=3, sticky="w", pady=(4, 0))

        def _on_pick(e=None):
            v = pick.get()
            if v == "Tất cả":
                f_lo.set("0")
                f_hi.set("0")
            else:
                ms = v.split("ms")[0]
                f_lo.set(ms)
                f_hi.set(ms)
        pick.bind("<<ComboboxSelected>>", _on_pick)
        r += 1
        inc_wr = tk.BooleanVar(value=bool(cfg.get("bs_wr", True)))
        ttk.Checkbutton(win, text="Sửa luôn WAIT_R_S (sửa cả 2 số min / max)", variable=inc_wr).grid(
            row=r, column=0, columnspan=4, sticky="w", padx=10, pady=(4, 0))
        r += 1

        def num(v, d):
            try:
                return float(v.get())
            except Exception:
                return d

        def apply():
            m = mode.get()
            lo_f, hi_f = num(f_lo, 0), num(f_hi, 0)
            c = load_config()
            c.update(bs_mode=m, bs_set=num(v_set, 1000), bs_mul=num(v_mul, 0.8), bs_add=num(v_add, -200),
                     bs_lo=num(v_lo, 300), bs_hi=num(v_hi, 5000), bs_f_lo=lo_f, bs_f_hi=hi_f, bs_wr=inc_wr.get())
            save_config(c)
            lo_c, hi_c = sorted((num(v_lo, 300), num(v_hi, 5000)))

            def change(ms):
                if m == "set":
                    ms = num(v_set, ms)
                elif m == "mul":
                    ms = ms * num(v_mul, 1.0)
                elif m == "add":
                    ms = ms + num(v_add, 0)
                else:
                    ms = min(max(ms, lo_c), hi_c)
                return max(50, int(round(ms / 10.0)) * 10)

            def in_filter(ms):
                return ms >= lo_f and (hi_f <= 0 or ms <= hi_f)

            n = 0
            changed = []
            for i in pool:
                a = self.actions[i]
                if a.get("type") == "sleep" and in_filter(float(a.get("ms", 0))):
                    new = change(float(a.get("ms", 0)))
                    if new != a.get("ms"):
                        a["ms"] = new
                        n += 1
                        changed.append(i)
                elif a.get("type") == "wait_r" and inc_wr.get():
                    mn, mx = float(a.get("min", 0.5)) * 1000, float(a.get("max", 1.5)) * 1000
                    if not in_filter((mn + mx) / 2):
                        continue
                    if m == "set":                 # giữ độ rộng khoảng, dời tâm về số mới
                        half = (mx - mn) / 2
                        mid = num(v_set, (mn + mx) / 2)
                        mn2, mx2 = mid - half, mid + half
                    else:
                        mn2, mx2 = change(mn), change(mx)
                    mn2, mx2 = max(0.05, round(mn2 / 1000.0, 2)), max(0.05, round(mx2 / 1000.0, 2))
                    if mx2 < mn2:
                        mn2, mx2 = mx2, mn2
                    if (mn2, mx2) != (a.get("min"), a.get("max")):
                        a["min"], a["max"] = mn2, mx2
                        n += 1
                        changed.append(i)
            win.destroy()
            self._refresh_list(select=changed or None)
            self.info_label.config(text=f"✏ Đã sửa {n} dòng chờ (↶ Hoàn tác nếu nhầm).")

        bf = ttk.Frame(win)
        bf.grid(row=r, column=0, columnspan=4, pady=10)
        ttk.Button(bf, text="Áp dụng", command=apply).pack(side="left", padx=4)
        ttk.Button(bf, text="Huỷ", command=win.destroy).pack(side="left", padx=4)
        win.grab_set()

    def randomize_sleeps(self):
        """SLEEP cố định → WAIT_R_S (chờ ngẫu nhiên trong khoảng) cho giống người thật, đỡ bị game nghi bot."""
        sel = self._sel_actions()
        pool = sel if sel else list(range(len(self.actions)))
        cand = [i for i in pool if self.actions[i].get("type") in ("sleep", "wait_r")]
        if not cand:
            messagebox.showinfo("Random SLEEP", "Không có dòng SLEEP nào trong các dòng đang chọn.")
            return
        cfg = load_config()
        win = tk.Toplevel(self)
        win.title("🎲 Random thời gian SLEEP")
        win.transient(self)
        win.resizable(False, False)
        scope = f"{len(cand)} dòng SLEEP " + ("trong các dòng đang chọn" if sel else "trong CẢ script (chưa chọn dòng nào)")
        ttk.Label(win, text=scope, font=("Segoe UI", 9, "bold")).grid(row=0, column=0, columnspan=4, sticky="w", padx=10, pady=(10, 4))
        mode = tk.StringVar(value=cfg.get("rs_mode", "pct"))
        pct = tk.StringVar(value=str(cfg.get("rs_pct", 30)))
        add_a = tk.StringVar(value=str(cfg.get("rs_add_a", 200)))
        add_b = tk.StringVar(value=str(cfg.get("rs_add_b", 1500)))
        min_ms = tk.StringVar(value=str(cfg.get("rs_min_ms", 0)))
        ttk.Radiobutton(win, text="Dao động ± (%):", variable=mode, value="pct").grid(row=1, column=0, sticky="w", padx=10)
        ttk.Entry(win, textvariable=pct, width=6).grid(row=1, column=1, sticky="w")
        ttk.Label(win, text="vd SLEEP 5000 ± 30% → chờ 3.5 – 6.5 giây", foreground="gray").grid(row=1, column=2, columnspan=2, sticky="w", padx=6)
        ttk.Radiobutton(win, text="Cộng thêm (ms) từ:", variable=mode, value="add").grid(row=2, column=0, sticky="w", padx=10)
        ttk.Entry(win, textvariable=add_a, width=6).grid(row=2, column=1, sticky="w")
        ttk.Label(win, text="đến").grid(row=2, column=2, sticky="w", padx=4)
        ttk.Entry(win, textvariable=add_b, width=6).grid(row=2, column=3, sticky="w")
        ttk.Label(win, text="vd SLEEP 300 + 200..1500 → chờ 0.5 – 1.8 giây", foreground="gray").grid(row=3, column=0, columnspan=4, sticky="w", padx=30)
        ttk.Label(win, text="Bỏ qua SLEEP ngắn hơn (ms):").grid(row=4, column=0, sticky="w", padx=10, pady=4)
        ttk.Entry(win, textvariable=min_ms, width=6).grid(row=4, column=1, sticky="w")
        ins_a = tk.StringVar(value=str(cfg.get("rs_ins_a", 0.5)))
        ins_b = tk.StringVar(value=str(cfg.get("rs_ins_b", 2.0)))
        ttk.Radiobutton(win, text="THÊM dòng WAIT_R_S ngay dưới mỗi SLEEP, từ (giây):", variable=mode,
                        value="insert").grid(row=7, column=0, sticky="w", padx=10, pady=(6, 0))
        ttk.Entry(win, textvariable=ins_a, width=6).grid(row=7, column=1, sticky="w", pady=(6, 0))
        ttk.Label(win, text="đến").grid(row=7, column=2, sticky="w", padx=4, pady=(6, 0))
        ttk.Entry(win, textvariable=ins_b, width=6).grid(row=7, column=3, sticky="w", pady=(6, 0))
        ttk.Label(win, text="SLEEP giữ nguyên, dưới nó có thêm 1 dòng chờ ngẫu nhiên (đã có sẵn thì không thêm lần nữa)",
                  foreground="gray").grid(row=8, column=0, columnspan=4, sticky="w", padx=30)
        auto_v = tk.BooleanVar(value=bool(cfg.get("rs_auto", False)))
        ttk.Checkbutton(win, text="Từ giờ: SLEEP mới (khi ▶ Ghi hoặc bấm nút SLEEP) TỰ có dòng WAIT_R_S này bên dưới",
                        variable=auto_v).grid(row=9, column=0, columnspan=4, sticky="w", padx=10, pady=(4, 0))
        undo_sleep = tk.BooleanVar(value=False)
        ttk.Checkbutton(win, text="Đổi ngược: WAIT_R_S → SLEEP cố định (lấy giữa khoảng)", variable=undo_sleep).grid(
            row=11, column=0, columnspan=4, sticky="w", padx=10)

        def num(v, d):
            try:
                return float(v.get())
            except Exception:
                return d

        def apply():
            lo_ms = num(min_ms, 0)
            c = load_config()
            ia, ib = sorted((max(0.05, num(ins_a, 0.5)), max(0.05, num(ins_b, 2.0))))
            c.update(rs_mode=mode.get(), rs_pct=num(pct, 30), rs_add_a=num(add_a, 200), rs_add_b=num(add_b, 1500),
                     rs_min_ms=lo_ms, rs_ins_a=ia, rs_ins_b=ib, rs_auto=auto_v.get())
            save_config(c)
            self._rs_auto = (auto_v.get(), ia, ib)
            n = 0
            if mode.get() == "insert" and not undo_sleep.get():
                for i in sorted(cand, reverse=True):
                    a = self.actions[i]
                    nxt = self.actions[i + 1] if i + 1 < len(self.actions) else None
                    if a.get("type") != "sleep" or float(a.get("ms", 0)) < lo_ms or (nxt and nxt.get("type") == "wait_r"):
                        continue
                    self.actions.insert(i + 1, {"type": "wait_r", "min": ia, "max": ib})
                    n += 1
                win.destroy()
                self._refresh_list()
                self.info_label.config(text=f"🎲 Đã thêm {n} dòng WAIT_R_S {ia:g}-{ib:g}s dưới SLEEP"
                                            + (" · SLEEP mới cũng tự thêm" if auto_v.get() else "") + " (↶ Hoàn tác nếu nhầm).")
                return
            for i in cand:
                a = self.actions[i]
                if undo_sleep.get():
                    if a.get("type") == "wait_r":
                        mid = (float(a.get("min", 0.5)) + float(a.get("max", 1.5))) / 2.0
                        self.actions[i] = {"type": "sleep", "ms": int(round(mid * 100)) * 10}
                        n += 1
                    continue
                if a.get("type") == "wait_r":
                    base = (float(a.get("min", 0.5)) + float(a.get("max", 1.5))) / 2.0 * 1000
                else:
                    base = float(a.get("ms", 1000))
                if base < lo_ms:
                    continue
                if mode.get() == "pct":
                    p_ = max(0.0, min(95.0, num(pct, 30))) / 100.0
                    lo, hi = base * (1 - p_), base * (1 + p_)
                else:
                    a1, b1 = sorted((num(add_a, 200), num(add_b, 1500)))
                    lo, hi = base + a1, base + b1
                lo, hi = max(0.05, lo / 1000.0), max(0.05, hi / 1000.0)
                if hi - lo < 0.01:
                    continue
                self.actions[i] = {"type": "wait_r", "min": round(lo, 2), "max": round(hi, 2)}
                n += 1
            win.destroy()
            self._refresh_list(select=cand)
            self.info_label.config(text=f"🎲 Đã đổi {n} dòng " + ("về SLEEP cố định" if undo_sleep.get() else "sang chờ ngẫu nhiên WAIT_R_S")
                                        + " (↶ Hoàn tác nếu nhầm).")

        bf = ttk.Frame(win)
        bf.grid(row=12, column=0, columnspan=4, pady=10)
        ttk.Button(bf, text="Áp dụng", command=apply).pack(side="left", padx=4)
        ttk.Button(bf, text="Huỷ", command=win.destroy).pack(side="left", padx=4)
        win.grab_set()

    def add_note(self):
        note = simpledialog.askstring("Ghi chú", "Nhập ghi chú:")
        if note:
            self._add_action({"type": "note", "text": note})

    def add_sample_text(self):
        text = simpledialog.askstring("Thêm TEXT", "Nhập nội dung text muốn gõ:", initialvalue="chung ta cung nhau")
        if not text:
            return
        self._add_action({"type": "text", "text": text})
        self.info_label.config(text=f"Đã thêm TEXT: {text[:40]}")

    def add_key_esc(self):
        self._add_action({"type": "key", "key": "ESC"})
        self.info_label.config(text="Đã thêm KEY ESC.")

    def add_key(self):
        key = simpledialog.askstring("KEY", "Nhập key (ENTER / BACK / HOME / DEL / TAB / RECENT / số keycode...):",
                                     initialvalue="BACK")
        if key:
            self._add_action({"type": "key", "key": key.strip().upper()})

    def add_notify_after(self):
        time_str = simpledialog.askstring("Hẹn giờ", "Sau bao lâu?\nVí dụ: 30:20 (30 phút 20 giây) hoặc 1820 (giây)",
                                          initialvalue="30:20")
        if not time_str:
            return
        msg = simpledialog.askstring("Nội dung", "Nội dung thông báo:", initialvalue="Máy chủ cần thao tác tiếp theo")
        self._add_action({"type": "notify_after", "time": time_str.strip(),
                          "msg": (msg or "Cần thao tác tiếp theo").strip()})

    def add_include(self):
        path = filedialog.askopenfilename(title="Chọn file script .txt sẽ được gọi thêm",
                                          filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not path:
            return
        self._add_action({"type": "include", "path": os.path.abspath(path)})
        self.info_label.config(text=f"Đã thêm INCLUDE {os.path.basename(path)}")

    def wrap_loop(self):
        idx = self._sel_actions()
        n = simpledialog.askinteger("LOOP", "Lặp bao nhiêu lần?", initialvalue=3, minvalue=1, maxvalue=100000)
        if not n:
            return
        if idx:
            a, b = min(idx), max(idx)
            self.actions.insert(b + 1, {"type": "end_loop"})
            self.actions.insert(a, {"type": "loop", "count": n})
            self._refresh_list(select=list(range(a, b + 3)))
            self.info_label.config(text=f"Đã bọc dòng {a + 1}–{b + 1} trong LOOP ×{n}")
        else:
            self._add_action({"type": "loop", "count": n}, refresh=False)
            self._add_action({"type": "end_loop"})
            self.info_label.config(text="Đã thêm LOOP/END_LOOP ở cuối — kéo các lệnh vào giữa.")

    def _labels(self):
        return [a.get("label") for a in self.actions if a.get("type") == "label"]

    def add_label(self):
        name = simpledialog.askstring("LABEL", "Tên nhãn (không dấu cách):", initialvalue=f"L{len(self._labels()) + 1}")
        if not name:
            return
        self._add_action({"type": "label", "label": safe_name(name)})

    def add_goto(self):
        labels = self._labels()
        hint = ("Nhãn có sẵn: " + ", ".join(labels)) if labels else "Chưa có LABEL nào — hãy thêm LABEL trước."
        name = simpledialog.askstring("GOTO", f"Nhảy tới nhãn nào?\n{hint}", initialvalue=labels[0] if labels else "")
        if not name:
            return
        cnt = simpledialog.askinteger("GOTO", "Nhảy tối đa bao nhiêu lần?\n(0 = vô hạn, cẩn thận lặp mãi)",
                                      initialvalue=1, minvalue=0)
        if cnt is None:
            return
        self._add_action({"type": "goto", "label": safe_name(name), "count": cnt})

    def repeat_selected(self):
        idx = self._sel_actions()
        if not idx:
            messagebox.showinfo("Chọn lệnh", "Hãy chọn một hoặc nhiều dòng lệnh muốn nhân bản.\n"
                                             "Mẹo: dùng «Bọc LOOP» nếu muốn lặp mà không làm dài script.")
            return
        times = simpledialog.askinteger("Nhân bản thao tác",
                                        f"Lặp lại {len(idx)} lệnh đã chọn bao nhiêu lần?\n(2 = chạy 2 lần, ...)",
                                        initialvalue=2, minvalue=1, maxvalue=50)
        if not times or times <= 1:
            return
        selected = [self.actions[i] for i in idx]
        insert_at = max(idx) + 1
        for _ in range(times - 1):
            for act in selected:
                self.actions.insert(insert_at, copy.deepcopy(act))
                insert_at += 1
        self._refresh_list()
        self.info_label.config(text=f"Đã nhân bản {len(idx)} lệnh × {times} lần.")

    def create_random_tap_group(self):
        idx = self._sel_actions()
        taps = [i for i in idx if self.actions[i].get("type") == "tap"]
        if len(taps) < 2:
            messagebox.showinfo("Chọn điểm", "Hãy chọn (highlight) ít nhất 2 dòng TAP để gom thành 1 TAP random.\n"
                                             "Giữ Ctrl để chọn nhiều dòng.")
            return
        first = self.actions[taps[0]]
        res = first.get("res")
        points = [list(scale_xy(self.actions[i].get("res"), res, self.actions[i]["x"], self.actions[i]["y"]))
                  for i in taps]
        for i in sorted(taps, reverse=True):
            del self.actions[i]
        new = {"type": "tap_random", "points": points}
        if res:
            new["res"] = list(res)
        self.actions.insert(taps[0], new)
        self._refresh_list(select=[taps[0]])
        self.info_label.config(text=f"Đã tạo TAP_RANDOM từ {len(points)} điểm.")

    # ------------------------------------------------------------------
    # Nhận diện ảnh
    # ------------------------------------------------------------------
    def _import_template(self, path):
        """Copy ảnh vào thư mục templates (tên không dấu cách)."""
        dest = os.path.join(self.templates_dir, safe_name(os.path.basename(path)))
        if os.path.abspath(path) != os.path.abspath(dest):
            try:
                shutil.copy2(path, dest)
                return os.path.abspath(dest)
            except Exception:
                pass
        return os.path.abspath(path)

    def _ask_image(self, title):
        return filedialog.askopenfilename(title=title, initialdir=self.templates_dir,
                                          filetypes=[("Ảnh", "*.png *.jpg *.jpeg *.bmp"), ("All", "*.*")])

    def start_crop_template(self):
        if self.original_img is None:
            messagebox.showwarning("Chưa có ảnh", "Hãy chụp màn hình trước.")
            return
        self.mode.set("crop")
        self.info_label.config(text="Kéo chọn vùng hình ảnh cần nhận dạng → thả chuột để xem trước và lưu template")

    def _preview_and_save_template(self, crop_img, x1, y1, x2, y2):
        win = tk.Toplevel(self)
        win.title("Xem trước template")
        win.geometry("500x800")
        win.transient(self)
        win.grab_set()
        win.resizable(False, False)

        w, h = crop_img.size
        ttk.Label(win, text=f"Kích thước: {w}x{h} px  |  Vùng: ({x1},{y1}) → ({x2},{y2})").pack(pady=4)
        scale = min(240 / w, 240 / h, 2.0)
        preview = crop_img.resize((max(1, int(w * scale)), max(1, int(h * scale))), RS_NEAREST)
        photo = ImageTk.PhotoImage(preview)
        lbl = ttk.Label(win, image=photo)
        lbl.image = photo
        lbl.pack(pady=4)
        ttk.Label(win, text="Mẹo: cắt sát đối tượng, tránh quá nhiều nền trống.", foreground="gray").pack(pady=2)

        # 📸 Ảnh trên Coord chỉ là 1 khung tĩnh → quay thêm 12 khung THẬT của ô này để biết nút có động không
        anim = {"frames": [], "crops": [], "best": None, "pct": 0.0, "k": 0}
        anim_var = tk.BooleanVar(value=False)
        anim_status = tk.StringVar(value="📸 Đang quay 12 khung của ô này để xem nút có động không..." if self.serial
                                   else "📸 Không có máy → chỉ dùng ảnh tĩnh này")
        win._anim_keep = (anim_var, anim_status)      # giữ biến sống theo cửa sổ (không bị dọn khi luồng quay xong)
        af = ttk.LabelFrame(win, text="Nút động (nhấp nháy / glow / phóng to thu nhỏ / đổi khung)")
        af.pack(fill="x", padx=10, pady=4)
        ttk.Label(af, textvariable=anim_status, wraplength=450, justify="left").pack(anchor="w")
        ttk.Checkbutton(af, variable=anim_var,
                        text="Dùng khung CHUẨN nhất làm ảnh mẫu + thêm các khung khác,\n"
                             "mặt nạ bỏ glow, SCALE, XY + CONFIRM=2 (khuyên dùng khi nút động)").pack(anchor="w")

        def _alive_win():
            try:
                return bool(win.winfo_exists())
            except Exception:
                return False

        def _play():                                    # xem trước chạy lại các khung thật (thấy rõ phần động)
            if not _alive_win() or not anim["crops"]:
                return
            c_ = anim["crops"][anim["k"] % len(anim["crops"])]
            anim["k"] += 1
            ph = ImageTk.PhotoImage(c_.resize((max(1, int(w * scale)), max(1, int(h * scale))), RS_NEAREST))
            lbl.configure(image=ph)
            lbl.image = ph
            win.after(150, _play)

        def _grab():
            frames = self.grab_frames(12, 0.1)
            if len(frames) < 3:
                self.after(0, lambda: _alive_win() and anim_status.set("📸 Không quay được khung hình → dùng ảnh tĩnh này"))
                return
            ow, oh = self.original_img.size
            crops = []
            for f in frames:
                kx, ky = f.size[0] / float(ow), f.size[1] / float(oh)
                crops.append(f.crop((int(x1 * kx), int(y1 * ky), int(x2 * kx), int(y2 * ky))).resize((w, h)))
            arr = np.stack([np.asarray(c_.convert("RGB"), dtype=np.float32) for c_ in crops])
            med = np.median(arr, axis=0)
            best = int(np.argmin([np.abs(a_ - med).mean() for a_ in arr]))      # khung giống "trung bình" nhất
            _, pct = make_motion_mask(crops)
            diff_now = float(np.abs(np.asarray(crop_img.convert("RGB"), dtype=np.float32) - med).mean())
            anim.update(frames=frames, crops=crops, best=crops[best], pct=pct)
            moving = pct >= 3.0 or float(arr.std(axis=0).mean()) > 6
            msg = (f"⚠ Nút ĐANG ĐỘNG ({pct:.0f}% ô thay đổi giữa các khung) — ảnh tĩnh vừa cắt "
                   + ("lệch khá nhiều so với khung thường gặp" if diff_now > 12 else "tạm ổn")
                   + ". Nên bật ô dưới. Ảnh xem trước đang chạy lại 12 khung thật."
                   if moving else "✅ Nút đứng yên giữa các khung → dùng ảnh này là chuẩn.")

            def _ui():
                if not _alive_win():
                    return
                anim_status.set(msg)
                anim_var.set(moving)
                if moving:
                    _play()
            self.after(0, _ui)
        if self.serial and self.original_img is not None and self.anim_auto_var.get():
            threading.Thread(target=_grab, daemon=True).start()
        elif self.serial:
            anim_status.set("📸 Đang tắt 'Ảnh động' (hàng Ghi chạm) → chỉ dùng ảnh tĩnh này")

        cx, cy = (x1 + x2) // 2, (y1 + y2) // 2
        kind_var = tk.StringVar(value="wait_tap_if")
        kf = ttk.LabelFrame(win, text=f"Dùng ảnh này để (toạ độ tâm: {cx},{cy})")
        kf.pack(fill="x", padx=10, pady=4)
        for text, val in (("WAIT_TAP_IF — chờ ảnh hiện ĐÚNG chỗ rồi chạm (khuyên dùng)", "wait_tap_if"),
                          ("TAP_IF — có ảnh ở đúng chỗ thì chạm, không có thì bỏ qua", "tap_if"),
                          ("IF_IMG_AT — có/không có ảnh ở đúng chỗ → chạy script", "if_img_at"),
                          ("FIND_TAP — tìm khắp màn hình (kiểu cũ)", "find_tap")):
            ttk.Radiobutton(kf, text=text, variable=kind_var, value=val).pack(anchor="w")

        name_var = tk.StringVar(value=f"tpl_{int(time.time())}")
        fr = ttk.Frame(win)
        fr.pack(pady=4)
        ttk.Label(fr, text="Tên file:").pack(side="left")
        ttk.Entry(fr, textvariable=name_var, width=24).pack(side="left", padx=4)

        def do_save():
            name = safe_name(name_var.get())
            if not name:
                messagebox.showwarning("Thiếu tên", "Nhập tên file.", parent=win)
                return
            path = os.path.join(self.templates_dir, name if name.lower().endswith(".png") else name + ".png")
            kind = kind_var.get()
            then_s = else_s = ""
            if kind == "if_img_at":
                then_s = filedialog.askopenfilename(parent=win, title="CÓ ảnh ở đúng chỗ → chạy script nào?",
                                                    filetypes=[("Text", "*.txt"), ("All", "*.*")])
                if not then_s:
                    return
                else_s = filedialog.askopenfilename(parent=win, title="KHÔNG có → chạy script nào? (Cancel = bỏ qua)",
                                                    filetypes=[("Text", "*.txt"), ("All", "*.*")])
            use_anim = bool(anim_var.get() and anim["best"] is not None)
            try:
                (anim["best"] if use_anim else crop_img).save(path, "PNG")
            except Exception as e:
                messagebox.showerror("Lỗi", str(e), parent=win)
                return
            p = os.path.abspath(path)
            if kind == "find_tap":
                self._add_action({"type": "find_tap", "path": p, "min_score": 0.65})
            else:
                act = {"type": kind, "path": p, "x": cx, "y": cy, "radius": 60, "min_score": 0.75, "exact": False}
                if kind == "wait_tap_if":
                    act.update(timeout=10, fail="")
                if kind == "if_img_at":
                    act.update(then=os.path.abspath(then_s), **{"else": os.path.abspath(else_s) if else_s else ""})
                self._add_action(act)
                if use_anim:                            # khung khác + mặt nạ + SCALE + XY + CONFIRM từ 12 khung đã quay
                    frames = anim["frames"]

                    def _an():
                        r_ = self._analyse_frames(act, frames)
                        self.after(0, lambda: (self._refresh_list(),
                                               self.info_label.config(text=f"📸 {os.path.basename(path)}: {r_}"[:400])))
                    threading.Thread(target=_an, daemon=True).start()
            win.destroy()
            self.info_label.config(text=f"Đã lưu template {os.path.basename(path)} và thêm {kind.upper()}"
                                        + ("" if kind == "find_tap" else f" tại ({cx},{cy}).")
                                        + (" 📸 Đang thêm khung / mặt nạ / SCALE..." if use_anim and kind != "find_tap" else ""))

        bf = ttk.Frame(win)
        bf.pack(pady=10)
        ttk.Button(bf, text="Lưu template", command=do_save, width=16).pack(side="left", padx=8)
        ttk.Button(bf, text="Hủy", command=win.destroy, width=10).pack(side="left", padx=8)

    def add_find_tap_from_file(self):
        path = self._ask_image("Chọn ảnh template")
        if not path:
            return
        path = self._import_template(path)
        self._add_action({"type": "find_tap", "path": path, "min_score": 0.65})
        self.info_label.config(text=f"Đã thêm FIND_TAP: {os.path.basename(path)}")

    def add_wait_tap(self):
        path = self._ask_image("Chọn ảnh sẽ đợi xuất hiện")
        if not path:
            return
        timeout = simpledialog.askinteger("Thời gian đợi", "Đợi tối đa bao nhiêu giây?\n(0 = đợi vô hạn cho đến khi thấy)",
                                          initialvalue=0, minvalue=0)
        path = self._import_template(path)
        self._add_action({"type": "wait_tap", "path": path, "min_score": 0.65, "timeout": timeout or 0})
        self.info_label.config(text=f"Đã thêm WAIT_TAP: {os.path.basename(path)}")

    def add_watch_tap(self):
        path = self._ask_image("Chọn ảnh sẽ được theo dõi (nếu xuất hiện thì click)")
        if not path:
            return
        path = self._import_template(path)
        self._add_action({"type": "watch_tap", "path": path, "min_score": 0.65})
        self.info_label.config(text=f"Đã thêm WATCH_TAP: {os.path.basename(path)}")

    def add_image_trigger(self):
        """Thấy ảnh → chạy 1 script .txt (không thấy → script khác, tùy chọn)."""
        img_path = self._ask_image("Chọn ảnh cần nhận diện")
        if not img_path:
            return
        ok_s = filedialog.askopenfilename(title="Thấy ảnh → chạy script (.txt) nào?",
                                          filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not ok_s:
            return
        fail_s = filedialog.askopenfilename(title="KHÔNG thấy → chạy script nào? (Cancel = bỏ qua)",
                                            filetypes=[("Text", "*.txt"), ("All", "*.*")])
        img_path = self._import_template(img_path)
        self._add_action({"type": "find_include", "path": img_path, "min_score": 0.65,
                          "success": os.path.abspath(ok_s), "fail": os.path.abspath(fail_s) if fail_s else ""})
        self.info_label.config(text=f"Đã thêm: thấy {os.path.basename(img_path)} → chạy {os.path.basename(ok_s)}")

    def add_if(self):
        img = self._ask_image("IF: chọn ảnh cần kiểm tra")
        if not img:
            return
        then_s = filedialog.askopenfilename(title="Nếu THẤY ảnh → chạy script nào?",
                                            filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not then_s:
            return
        else_s = filedialog.askopenfilename(title="Nếu KHÔNG thấy → chạy script nào? (Cancel = bỏ qua)",
                                            filetypes=[("Text", "*.txt"), ("All", "*.*")])
        img = self._import_template(img)
        self._add_action({"type": "if_img", "path": img, "then": os.path.abspath(then_s),
                          "else": os.path.abspath(else_s) if else_s else "", "min_score": 0.65})
        self.info_label.config(text=f"Đã thêm IF {os.path.basename(img)}")

    def test_template(self):
        """Thử khớp template trên ảnh đang chụp, khoanh vị trí + điểm số."""
        if not CV2_AVAILABLE:
            messagebox.showwarning("Thiếu OpenCV", "Chức năng này cần:\n\npip install opencv-python numpy")
            return
        if self.original_img is None:
            messagebox.showwarning("Chưa có ảnh", "Hãy chụp màn hình trước.")
            return
        path, min_score, tres, edge = None, 0.65, None, False
        idx = self._sel_actions()
        if idx:
            a = self.actions[idx[0]]
            if a.get("type") in IMAGE_TYPES and a.get("path"):
                path, min_score = a["path"], float(a.get("min_score", 0.65))
                tres = a.get("tpl_res") or a.get("res")
                edge = bool(a.get("edge"))
        if not path or not os.path.isfile(path):
            path = self._ask_image("Chọn ảnh template để thử")
            if not path:
                return
        sw = self.original_img.size[0]
        k0 = sw / float(tres[0]) if tres and tres[0] else 1.0
        # Thử đúng tỉ lệ lúc cắt ảnh trước, rồi dò thêm vài tỉ lệ (máy đổi độ phân giải / DPI)
        best, best_k = None, k0
        for k in [k0] + [k0 * f for f in (0.75, 0.8, 0.9, 1.1, 1.25, 1.333)] + [1.0, 1440 / 1080.0, 1080 / 1440.0]:
            r = match_template(self.original_img, path, k, edge=edge)
            if r is not None and (best is None or r[0] > best[0] + 0.02):
                best, best_k = r, k
            if best is not None and best[0] >= max(min_score, 0.9):
                break
        r = best
        if r is None:
            messagebox.showerror("Lỗi", "Không đọc được template, hoặc template lớn hơn ảnh màn hình.")
            return
        score, (x, y, w, h) = r
        r0 = match_template(self.original_img, path, k0, edge=edge)
        score0 = r0[0] if r0 else 0.0
        self._display_image()
        ok = score >= min_score
        col = "#00ff66" if ok else "red"
        cx1, cy1 = self._device_to_canvas(x, y)
        cx2, cy2 = self._device_to_canvas(x + w, y + h)
        self.canvas.create_rectangle(cx1, cy1, cx2, cy2, outline=col, width=3, tags="tplmatch")
        self.canvas.create_text(cx1, cy1 - 4, text=f"{score:.3f}", fill=col, anchor="sw",
                                font=("Segoe UI", 11, "bold"), tags="tplmatch")
        verdict = "TÌM THẤY" if ok else "KHÔNG đạt ngưỡng"
        msg = (f"Template {os.path.basename(path)}: score {score:.3f} (ngưỡng {min_score}) → "
               f"{verdict}, tâm tại ({x + w // 2},{y + h // 2})")
        if tres:
            msg += f" · ảnh cắt ở {tres[0]}x{tres[1]}, màn hiện {sw}x{self.original_img.size[1]}"
        if abs(best_k - k0) > 0.01 and score - score0 > 0.05:
            msg += (f" · ⚠ đúng tỉ lệ chỉ {score0:.3f}, phải phóng x{best_k / k0:.2f} mới khớp → "
                    f"máy đã đổi độ phân giải/DPI so với lúc cắt ảnh: đặt lại độ phân giải cũ hoặc cắt lại ảnh")
        self.info_label.config(text=msg)

    # ------------------------------------------------------------------
    # Ghi chạm thật trên máy
    # ------------------------------------------------------------------
    def start_touch_record(self):
        if not self.serial:
            messagebox.showwarning("Chưa chọn máy", "Chọn thiết bị trước.")
            return
        if self._recording:
            self.info_label.config(text="Đang ghi rồi. Bấm ■ để dừng.")
            return
        self._recording = True
        self._rec_paused = False
        self._ctl_last = None
        self._frames.clear()
        if not self.auto_var.get():
            self.auto_var.set(True)              # ghi (kể cả gắn ảnh sau) cần màn hình cập nhật liên tục
            self._toggle_auto()
        self._rec_last_up = None                 # khoảng chờ dùng chung cho mọi nguồn chạm
        self._rec_start_n = len(self.actions)
        args = (self.serial, (self.screen_w, self.screen_h), self.use_curve_var.get())
        threading.Thread(target=self._record_touch_loop, args=args, daemon=True).start()
        threading.Thread(target=self._record_pw_loop, args=args, daemon=True).start()

    def pause_touch_record(self):
        if not self._recording:
            self.info_label.config(text="Chưa bật ghi chạm.")
            return
        self._rec_paused = not self._rec_paused
        self.info_label.config(text="Đã tạm dừng ghi. Chụp ảnh, thêm lệnh, rồi bấm ❚❚ để ghi tiếp."
                               if self._rec_paused else "Tiếp tục ghi...")

    def stop_touch_record(self):
        if not self._recording:
            return
        self._recording = False
        proc = self._rec_proc
        if proc:
            try:
                proc.terminate()
            except Exception:
                pass
        self.info_label.config(text=f"Đã dừng ghi. Có {len(self.actions)} lệnh.")

    def _rec_add(self, acts):
        acts = self._attach_images(acts)
        for a in acts:
            self._add_action(a, refresh=False)
        self._refresh_list()
        self.actions_list.see("end")
        self.info_label.config(text=f"Ghi: {describe_action(acts[-1])}")

    def _record_pw_loop(self, serial, screen, curve):
        """Ghi cú bấm làm trên View Phone (PhoneWall ghi ra toolclick_shared/touch_log.jsonl)."""
        sw, sh = screen
        path = os.path.join(_shared_dir(), "touch_log.jsonl")
        try:
            pos = os.path.getsize(path)
        except OSError:
            pos = 0
        down = None
        moves = 0                      # số lần PhoneWall báo "move" trong cú chạm đang giữ
        pw_moves = False               # PhoneWall bản mới có báo "move" → phân biệt chạm / vuốt chắc chắn
        dbg = os.path.join(DATA_DIR, "ghi_cham_log.txt")

        def note(msg):
            try:
                with open(dbg, "a", encoding="utf-8") as f_:
                    f_.write(time.strftime("%H:%M:%S ") + msg + "\n")
            except Exception:
                pass
        warned = set()
        t_start, got_any, hinted = time.time(), False, False
        while self._recording:
            time.sleep(0.1)
            # 12 giây chưa nhận cú bấm nào (cả tay lẫn PhoneWall) → nói rõ đang chờ ở đâu
            if not hinted and not got_any and time.time() - t_start > 12 and not self._rec_paused \
                    and len(self.actions) == getattr(self, "_rec_start_n", len(self.actions)):
                hinted = True
                ok = os.path.exists(path)
                age = int(time.time() - os.path.getmtime(path)) if ok else -1
                self._log("Chưa nhận cú bấm nào. Chạm TAY trên máy " + serial + ", hoặc bấm trên PhoneWall "
                          + ("(PhoneWall chưa ghi lần bấm nào vào " + path + " → mở PhoneWall bản mới)" if not ok
                             else f"(lần bấm PhoneWall gần nhất cách đây {age} giây)")
                          + ", hoặc bật 🖱 rồi click ảnh.")
            try:
                size = os.path.getsize(path)
            except OSError:
                continue
            if size < pos:
                pos = 0                                    # file bị làm mới
            if size == pos:
                continue
            try:
                with open(path, "r", encoding="utf-8") as f:
                    f.seek(pos)
                    chunk = f.read()
                    pos = f.tell()
            except Exception:
                continue
            for line in chunk.splitlines():
                try:
                    e = json.loads(line)
                except Exception:
                    continue
                got_any = True
                if serial not in (e.get("serial"), e.get("usb")):
                    other = e.get("serial") or "?"
                    if e.get("a") == "up" and other not in warned:
                        warned.add(other)            # bấm máy khác trên PhoneWall → nói rõ vì sao không ghi
                        nm = get_nickname(other)
                        self._log(f"⚠ Bạn đang bấm máy {nm or other} trên PhoneWall, nhưng Coord đang ghi máy "
                                  f"{serial} → không ghi. Chọn đúng máy ở ô Device rồi bấm lại.")
                    continue
                x = max(0, min(sw - 1, int(float(e.get("x", 0)) * sw)))
                y = max(0, min(sh - 1, int(float(e.get("y", 0)) * sh)))
                t = float(e.get("t", time.time()))
                if e.get("a") != "move":
                    note(f"PW {e.get('a')} ({x},{y}) t={t:.2f}")
                if e.get("a") == "move":
                    pw_moves = True
                    if down is not None:
                        moves += 1
                    continue
                if e.get("a") == "down":
                    if down is not None:
                        note("  ⚠ down trước chưa có up → bỏ")
                    down, moves = (x, y, t), 0
                    continue
                if e.get("a") != "up" or down is None or self._rec_paused:
                    down = None
                    continue
                (x1, y1, t1), down = down, None
                dur = int((t - t1) * 1000)
                far = ((x - x1) ** 2 + (y - y1) ** 2) ** 0.5 > tap_slop(sw, sh)
                if far and pw_moves and moves == 0:
                    # nhấn - nhả ở 2 chỗ khác nhau mà KHÔNG hề kéo chuột → không phải vuốt (mất 1 sự kiện): ghi là chạm
                    note(f"  ⚠ nhấn ({x1},{y1}) nhả ({x},{y}) không có kéo → ghi TAP tại chỗ nhả")
                    far, x1, y1, dur = False, x, y, 100
                if far and dur >= 4000 and moves <= 2:
                    note(f"  ⚠ 'vuốt' {dur}ms gần như không kéo → ghi TAP tại chỗ nhả")
                    far, x1, y1, dur = False, x, y, 100
                note(f"  → {'VUỐT' if far else ('GIỮ' if dur >= 500 else 'TAP')} dur={dur}ms moves={moves}")
                if far:
                    act = {"type": "swipe", "x1": x1, "y1": y1, "x2": x, "y2": y,
                           "dur": max(80, min(5000, dur)), "curve": curve}
                elif dur >= 500:
                    act = {"type": "long_press", "x": x1, "y": y1, "ms": min(10000, dur)}
                else:
                    act = {"type": "tap", "x": x1, "y": y1, "note": "rec", "_tp": min(t1, time.time())}
                self.after(0, self._control_record, act)

    def _record_touch_loop(self, serial, screen, curve):
        """Ghi chạm TAY trên màn hình điện thoại: đọc THẲNG file cảm ứng /dev/input/eventX (dạng nhị phân).
        Không dùng "getevent" vì qua adb, điện thoại gom chữ lại rồi mới gửi → bấm xong không thấy gì."""
        import struct
        sw, sh = screen
        self._log("Đang tìm màn cảm ứng của máy...")
        info = adb(serial, "shell", "getevent", "-lp", timeout=15).stdout or ""
        dbg = os.path.join(DATA_DIR, "ghi_cham_log.txt")       # để gửi khi lỗi

        def note(msg):
            try:
                with open(dbg, "a", encoding="utf-8") as f:
                    f.write(time.strftime("%H:%M:%S ") + msg + "\n")
            except Exception:
                pass
        note(f"--- bắt đầu ghi {serial} {screen} ---\n{info[-1500:]}")
        # Nhiều "thiết bị" có toạ độ cảm ứng (chuột ảo, bút, touchpad...) → chấm điểm, lấy MÀN CẢM ỨNG THẬT:
        # có INPUT_PROP_DIRECT (chạm thẳng lên màn) và tên có "touchscreen"; loại INPUT_PROP_POINTER (con trỏ ảo)
        dev, max_x, max_y, best = None, None, None, -99
        for block in re.split(r"(?m)^add device \d+:\s*", info)[1:]:
            mx = re.search(r"ABS_MT_POSITION_X\s*:.*?max\s+(\d+)", block)
            my = re.search(r"ABS_MT_POSITION_Y\s*:.*?max\s+(\d+)", block)
            if not (mx and my):
                continue
            nm = re.search(r'name:\s*"([^"]*)"', block)
            name = (nm.group(1) if nm else "").lower()
            score = 0
            score += 5 if "INPUT_PROP_DIRECT" in block else 0
            score -= 5 if "INPUT_PROP_POINTER" in block else 0
            score += 3 if "touchscreen" in name or name.endswith("_ts") or "tsp" in name else 0
            score += 1 if "touch" in name else 0
            score -= 3 if any(k in name for k in ("pen", "mouse", "virtual", "pad", "uinput")) else 0
            if score > best:
                best = score
                dev = block.split()[0].strip()
                max_x, max_y = int(mx.group(1)), int(my.group(1))
        note(f"màn cảm ứng: {dev} max {max_x}x{max_y}")
        if not dev:
            self._log("Không tìm thấy màn cảm ứng → chỉ ghi được cú bấm từ View Phone / click ảnh (🖱).")
            return
        abi = (adb(serial, "shell", "getprop", "ro.product.cpu.abi", timeout=8).stdout or "").strip()
        fmt = "<qqHHi" if "64" in abi else "<iiHHi"            # struct input_event: 24 byte (64-bit) / 16 byte
        size = struct.calcsize(fmt)

        def sx(v):
            return max(0, min(sw - 1, int(v * sw / (max_x + 1))))

        def sy(v):
            return max(0, min(sh - 1, int(v * sh / (max_y + 1))))

        try:
            proc = subprocess.Popen(adb_base(serial) + ["exec-out", "cat", dev], stdin=subprocess.DEVNULL,
                                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0,
                                    creationflags=NO_WINDOW)
        except Exception as e:
            self._log(f"Lỗi ghi chạm tay: {e}")
            return
        self._rec_proc = proc
        self._log(f"Đang ghi... chạm tay trên máy ({dev}), bấm trên View Phone, hoặc bật 🖱 rồi click ảnh. Bấm ■ để dừng.")

        EV_SYN, EV_KEY, EV_ABS = 0, 1, 3
        BTN_TOUCH, MT_X, MT_Y, MT_ID = 0x14A, 0x35, 0x36, 0x39
        st = {"down": False, "t_down": 0.0, "start": None, "x": None, "y": None, "last_up": None}

        def press(ts):
            if not st["down"]:
                st.update(down=True, t_down=ts, start=None, pc_down=time.time())

        def release(ts):
            if not st["down"]:
                return
            st["down"] = False
            if st["x"] is None or st["y"] is None:
                return
            if self._rec_paused:
                st["last_up"] = None
                return
            end = (st["x"], st["y"])
            start = st["start"] or end
            acts = []
            # khoảng chờ tính từ lần bấm TRƯỚC (tay hay chuột PhoneWall đều được) → trộn 2 kiểu ghi vẫn đúng SLEEP
            last_pc = getattr(self, "_ctl_last", None)
            if last_pc is not None and st.get("pc_down"):
                gap = int((st["pc_down"] - last_pc) * 1000)
            elif st["last_up"] is not None:
                gap = int((st["t_down"] - st["last_up"]) * 1000)
            else:
                gap = 0
            if 50 < gap < 120000:
                acts.append({"type": "sleep", "ms": round(gap / 10) * 10})
            self._ctl_last = time.time()
            dur = int((ts - st["t_down"]) * 1000)
            dist = ((end[0] - start[0]) ** 2 + (end[1] - start[1]) ** 2) ** 0.5
            if dist > tap_slop(sw, sh):
                acts.append({"type": "swipe", "x1": start[0], "y1": start[1], "x2": end[0], "y2": end[1],
                             "dur": max(80, min(5000, dur)), "curve": curve})
            elif dur >= 500:
                acts.append({"type": "long_press", "x": start[0], "y": start[1], "ms": min(10000, dur)})
            else:
                acts.append({"type": "tap", "x": start[0], "y": start[1], "note": "rec", "_tp": st.get("pc_down")})
            st["last_up"] = ts
            self.after(0, self._rec_add, acts)

        buf = b""
        nbytes = 0
        try:
            while self._recording:
                chunk = proc.stdout.read(size * 16)
                if not chunk:
                    note(f"luồng cảm ứng đóng sau {nbytes} byte (exit={proc.poll()})")
                    break
                if not nbytes:
                    note(f"nhận dữ liệu cảm ứng đầu tiên ({len(chunk)} byte, {fmt})")
                    self._log("Đã nhận chạm tay từ máy — đang ghi.")
                nbytes += len(chunk)
                buf += chunk
                while len(buf) >= size:
                    sec, usec, etype, code, value = struct.unpack(fmt, buf[:size])
                    buf = buf[size:]
                    ts = sec + usec / 1e6
                    if etype == EV_ABS:
                        if code == MT_X:
                            st["x"] = sx(value)
                        elif code == MT_Y:
                            st["y"] = sy(value)
                        elif code == MT_ID:
                            if value == -1:
                                release(ts)
                            else:
                                press(ts)
                    elif etype == EV_KEY and code == BTN_TOUCH:
                        if value == 1:
                            press(ts)
                        elif value == 0:
                            release(ts)
                    elif etype == EV_SYN and code == 0:
                        if st["down"] and st["start"] is None and st["x"] is not None and st["y"] is not None:
                            st["start"] = (st["x"], st["y"])
        except Exception as e:
            note(f"lỗi: {e}")
            self._log(f"Lỗi ghi chạm tay: {str(e)[:60]}")
        finally:
            try:
                proc.terminate()
            except Exception:
                pass
            self._rec_proc = None
            if self._recording:                     # luồng đọc cảm ứng chết nhưng vẫn đang ghi (View Phone / 🖱 vẫn chạy)
                self._log("⚠ Mất luồng đọc cảm ứng tay (rút cáp?). Cú bấm từ View Phone / 🖱 vẫn được ghi.")
            else:
                self.after(0, lambda: self.info_label.config(text=f"Đã dừng ghi. {len(self.actions)} lệnh"))

    # ------------------------------------------------------------------
    # Chạy thử trên máy
    # ------------------------------------------------------------------
    def test_selected(self):
        idx = self._sel_actions()
        if not idx:
            messagebox.showinfo("Chạy thử", "Hãy chọn dòng lệnh muốn chạy thử.")
            return
        self._start_test(idx)

    def test_from_selected(self):
        idx = self._sel_actions()
        start = min(idx) if idx else 0
        self._start_test(list(range(start, len(self.actions))))

    def test_all(self):
        self._start_test(list(range(len(self.actions))))

    # tô màu dòng trong danh sách khi chạy thử: xanh = đang chạy / đã chạy, đỏ = lỗi (dừng)
    RUN_COLORS = {"run": "#7CFC7C", "done": "#d8f5d8", "err": "#ff8080", "warn": "#ffe08a"}

    def _mark_step(self, idx, state):
        if idx is None:
            return

        def ui():
            if state == "run":
                for k, v in list(self._run_marks.items()):
                    if v == "run":
                        self._run_marks[k] = "done"
            self._run_marks[idx] = state
            self._apply_run_marks(see=idx)
        self.after(0, ui)

    def _apply_run_marks(self, see=None):
        lb = self.actions_list
        for pos, i in enumerate(self._view_map):
            st = self._run_marks.get(i)
            try:
                lb.itemconfig(pos, bg=self.RUN_COLORS.get(st, "white"))
            except Exception:
                pass
        if see is not None and see in self._view_map:
            lb.see(self._view_map.index(see))

    def clear_run_marks(self):
        self._run_marks = {}
        self._apply_run_marks()

    def stop_test(self):
        self._test_stop.set()
        self.info_label.config(text="Đang dừng chạy thử...")

    def _start_test(self, idxs):
        acts = []
        for i in idxs:                                   # nhớ dòng gốc → tô màu đúng dòng khi chạy
            a = copy.deepcopy(self.actions[i])
            a["_src"] = i
            acts.append(a)
        if not self.serial:
            messagebox.showwarning("Chưa chọn máy", "Chọn thiết bị trước.")
            return
        if not acts:
            self.info_label.config(text="Không có lệnh để chạy.")
            return
        if self._test_thread and self._test_thread.is_alive():
            self.info_label.config(text="Đang chạy thử rồi. Bấm ■ Dừng để dừng.")
            return
        self._test_stop.clear()
        self._run_marks = {}
        self._apply_run_marks()
        args = (acts, self.serial, (self.screen_w, self.screen_h))
        self._test_thread = threading.Thread(target=self._test_main, args=args, daemon=True)
        self._test_thread.start()

    def _test_main(self, acts, serial, screen):
        self._log("▶ Bắt đầu chạy thử...")
        self._test_err = None
        self._tls.screens = {}
        self.__dict__.setdefault("_states", {}).pop(serial, None)
        self._tls.single = True
        of = next((q for q in acts if q.get("type") == "on_fail" and q.get("fail")), None)
        streak = 0
        ctl = {"on": True, "pause": False}
        threading.Thread(target=self._state_watchdog, args=(acts, serial, screen, ctl), daemon=True).start()
        try:
            while True:
                self._run_actions(acts, serial, screen, 0)
                if not (self._test_err and of and streak < int(of.get("times", 3))):
                    break
                streak += 1                               # 🛟 nhánh thoát: chạy script phục hồi rồi chạy lại từ đầu
                step = self._test_err[0]
                self._log((f"🛟 Bước #{step + 1} lỗi: " if step is not None else "🛟 Lỗi: ") + f"{self._test_err[1]} → chạy "
                          f"{os.path.basename(of['fail'])} rồi chạy lại từ đầu (lần {streak}/{int(of.get('times', 3))})")
                ctl["pause"] = True                       # luồng canh nghỉ khi đang phục hồi
                self._state_to("LỖI", "", serial)
                self._test_err = None
                self._test_stop.clear()
                try:
                    self._run_script(of["fail"], serial, screen, 1)
                finally:
                    st_ = self.__dict__.setdefault("_states", {})
                    st_[serial] = ((st_.get(serial) or ("LỖI", 0))[0], time.time())   # đếm lại giờ
                    ctl["pause"] = False
                if self._test_stop.is_set():
                    break
        except Exception as e:
            ctl["on"] = False
            self._log(f"Lỗi khi chạy thử: {e}")
            return
        ctl["on"] = False
        self._tls.single = False
        if self._test_err:
            step = self._test_err[0]
            self._log((f"⛔ Dừng ở bước #{step + 1}: " if step is not None else "⛔ Dừng: ") + str(self._test_err[1]))
            self.after(0, lambda: self.bell())
        else:
            self._log("■ Đã dừng chạy thử." if self._test_stop.is_set() else "✔ Chạy thử xong.")
        if self._test_stop.is_set() or self._test_err:
            return
        if self.auto_var.get() is False and serial == self.serial:
            self.after(300, lambda: self.capture_screen(silent=True))

    def _sleep(self, sec):
        end = time.time() + max(0.0, sec)
        ctl = getattr(self._tls, "ctl", None)
        while not self._test_stop.is_set():
            if ctl is not None and ctl.get("kick"):          # Nhiều máy: máy này bị đánh dấu KẸT → ngắt lệnh đang chờ
                raise RuntimeError(ctl["kick"])
            left = end - time.time()
            if left <= 0:
                break
            time.sleep(min(0.1, left))

    def _run_actions(self, acts, serial, screen, depth):
        flat = expand_loops(acts)
        labels = {a.get("label"): k for k, a in enumerate(flat) if a.get("type") == "label"}
        goto_used = {}
        pc = 0
        steps = 0
        ctl = getattr(self._tls, "ctl", None)
        while pc < len(flat) and not self._test_stop.is_set():
            if ctl is not None and ctl.get("kick"):          # Nhiều máy: kẹt → thoát ra để phục hồi
                if depth == 0:
                    self._tls.err = (pc, ctl["kick"])
                return
            a = flat[pc]
            steps += 1
            if steps > 20000:
                self._log("Dừng: quá 20000 bước (có thể GOTO lặp vô hạn).")
                return
            if a.get("type") == "goto":
                lbl = a.get("label")
                lim = int(a.get("count", 1) or 0)
                used = goto_used.get(pc, 0)
                if lbl in labels and (lim <= 0 or used < lim):
                    goto_used[pc] = used + 1
                    self._log(f"[Thử] GOTO {lbl} (lần {used + 1})")
                    pc = labels[lbl]
                    continue
                pc += 1
                continue
            self._log(f"[Thử {pc + 1}/{len(flat)}] {describe_action(a)}")
            single = getattr(self._tls, "single", False)       # chạy thử 1 máy (không phải "Nhiều máy")
            src = a.get("_src") if (depth == 0 and single) else None
            self._mark_step(src, "run")
            err = self._exec_one(a, serial, screen, depth)
            if single and not err and depth == 0 and self._test_err and self._test_err[0] is None \
                    and not str(self._test_err[1]).startswith("⏰"):
                err = "trong script con: " + self._test_err[1]        # lỗi xảy ra trong script được gọi
            if err and not single and depth == 0 and getattr(self._tls, "guard", False) \
                    and not err.startswith("~"):
                self._tls.err = (pc, err)                    # Nhiều máy có ON_FAIL / STATE_MAX: lỗi → phục hồi / dừng máy này
                return
            if err and single:
                if err.startswith("~"):                   # không phải lỗi: không thấy ảnh ở lệnh "thấy thì bấm"
                    self._mark_step(src, "warn")
                elif self.stop_on_err_var.get():
                    self._mark_step(src, "err")
                    self._test_err = (src if depth == 0 else None, err)
                    self._test_stop.set()
                    return
                else:
                    self._mark_step(src, "err")
            pc += 1

    def _find_on_screen(self, serial, path, min_score, timeout):
        if not CV2_AVAILABLE:
            self._log("Bỏ qua: chạy thử nhận diện ảnh cần pip install opencv-python numpy")
            return None
        t0 = time.time()
        while not self._test_stop.is_set():
            img = grab_screen(serial, fast=True)
            r = match_template(img, path)
            if r and r[0] >= min_score:
                _, (x, y, w, h) = r
                return x + w // 2, y + h // 2, r[0]
            if timeout <= 0 or time.time() - t0 > timeout:
                if r:
                    self._log(f"Không thấy {os.path.basename(path)} (score cao nhất {r[0]:.3f} < {min_score})")
                return None
            self._sleep(0.5)
        return None

    @staticmethod
    def _color_now(serial, screen, x, y):
        """Màu trung bình quanh (x, y) theo toạ độ máy. Chụp nhanh: khung scrcpy (có thể nhỏ hơn màn thật →
        đổi toạ độ theo tỉ lệ), không có thì ảnh thô screencap (nhanh hơn PNG nhiều ở 1440x2960)."""
        img = grab_screen(serial, fast=True, live=True)
        if img is None:
            return None
        k = img.size[0] / float(screen[0]) if screen and screen[0] else 1.0
        return avg_color(img, min(int(x * k), img.size[0] - 1), min(int(y * k), img.size[1] - 1))

    def _gray_now(self, serial, screen, k=0.25):
        """Ảnh xám thu nhỏ mới nhất + hệ số toạ độ máy → ảnh, thời điểm."""
        img = grab_screen(serial, fast=True, live=True)
        if img is None or not screen or not screen[0]:
            return None, 0.0, 0.0
        t = time.time()
        g = gray_small(img, k)
        return g, g.shape[1] / float(screen[0]), t

    @staticmethod
    def _crop_arr(g, s, x, y, r):
        if r <= 0:
            return g, 0, 0
        h, w = g.shape[:2]
        x1, y1 = max(0, int((x - r) * s)), max(0, int((y - r) * s))
        x2, y2 = min(w, int((x + r) * s) + 1), min(h, int((y + r) * s) + 1)
        return g[y1:y2, x1:x2], x1, y1

    def _wait_still(self, serial, screen, x, y, r, timeout=5.0, thr=0.1, still_s=0.5):
        """Chờ vùng quanh (x, y) (r = 0: cả màn hình) đứng yên ≥ still_s giây (giống WAIT_STILL của toolclick).
        thr = % điểm ảnh được phép đổi. → (đứng yên?, % đổi cuối, số giây đã chờ)."""
        if not CV2_AVAILABLE:
            self._log("Bỏ qua chờ đứng yên: cần pip install opencv-python numpy")
            return True, 0.0, 0.0
        t0 = time.time()
        prev, since, diff = None, None, 999.0
        while not self._test_stop.is_set():
            g, s, t = self._gray_now(serial, screen)
            if g is not None:
                c, _, _ = self._crop_arr(g, s, x, y, r)
                if prev is not None and prev.shape == c.shape and c.size:
                    diff = float((np.abs(prev - c) > 20).mean() * 100.0)
                    if diff < thr:
                        since = since or t
                        if t - since >= still_s:
                            return True, diff, time.time() - t0
                    else:
                        since = None
                prev = c
            if time.time() - t0 >= timeout:
                break
            self._sleep(0.1)
        return False, diff, time.time() - t0

    def _find_motion(self, serial, screen, x, y, r, min_area=150):
        """Vật đang chuyển động quanh (x, y): so 2 khung cách ~0.1 giây → (cx, cy, diện tích, thời điểm) hoặc None."""
        g1, s, t1 = self._gray_now(serial, screen, 0.5)
        if g1 is None:
            return None
        self._sleep(0.1)
        g2, _, t2 = self._gray_now(serial, screen, 0.5)
        if g2 is None or g2.shape != g1.shape:
            return None
        c1, x1, y1 = self._crop_arr(g1, s, x, y, r)
        c2, _, _ = self._crop_arr(g2, s, x, y, r)
        if not c1.size:
            return None
        d = np.abs(c1 - c2).astype(np.uint8)
        d = cv2.GaussianBlur(d, (5, 5), 0)
        _, bw = cv2.threshold(d, 25, 255, cv2.THRESH_BINARY)
        bw = cv2.dilate(bw, None, iterations=2)
        cnts = cv2.findContours(bw, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)[-2]
        best = None
        for c in cnts:
            ar = cv2.contourArea(c)
            if ar >= min_area * s * s and (best is None or ar > best[0]):
                best = (ar, c)
        if best is None:
            return None
        mo = cv2.moments(best[1])
        if not mo["m00"]:
            return None
        cx, cy = mo["m10"] / mo["m00"] + x1, mo["m01"] / mo["m00"] + y1
        return int(cx / s), int(cy / s), int(best[0] / (s * s)), t2

    def _confirm_hit(self, a, serial, screen, hx, hy):
        """CONFIRM=n: thấy ảnh thêm n-1 khung liên tiếp (~0.1s), cùng chỗ, mới tính là thấy."""
        n = int(a.get("confirm", 1) or 1)
        if n <= 1:
            return True
        b_ = dict(a, confirm=1)
        tol = max(15, int(30 * (screen[0] / 1080.0 if screen and screen[0] else 1.0)))
        q0 = getattr(self._tls, "quiet", False)
        self._tls.quiet = True
        try:
            for _ in range(n - 1):
                self._sleep(0.1)
                h = self._find_near(b_, serial, screen, 0, frames=1)
                if not h or (not a.get("lead") and abs(h[0] - hx) + abs(h[1] - hy) > tol):
                    self._log(f"{os.path.basename(a.get('path', ''))} chỉ thoáng qua (không giữ {n} khung) → chưa bấm")
                    return False
        finally:
            self._tls.quiet = q0
        return True

    def _wait_gone(self, a, serial, screen, depth, sh, tx, ty, present):
        """GONE=giây: bấm xong nút phải biến mất; chưa mất → bấm lại 1 lần; vẫn còn → lỗi.txt / cảnh báo."""
        g = float(a.get("gone", 0) or 0)
        if g <= 0:
            return None
        for attempt in (1, 2):
            t_g = time.time()
            while time.time() - t_g < g and not self._test_stop.is_set():
                self._sleep(0.2)
                if not present():
                    self._log(f"✅ Nút đã biến mất sau {time.time() - t_g:.1f}s → bấm thành công")
                    return None
            if self._test_stop.is_set():
                return None
            if attempt == 1:
                self._log(f"Nút chưa biến mất sau {g:g}s → bấm lại 1 lần ({tx},{ty})")
                sh("input", "tap", tx, ty)
        msg = f"bấm 2 lần mà nút vẫn còn sau {g:g}s → thao tác chưa ăn"
        if a.get("fail") and (a.get("type") == "wait_tap_if" or float(a.get("timeout", 0) or 0) > 0):
            self._log(msg + f" → chạy {os.path.basename(a['fail'])}")
            self._run_script(a["fail"], serial, screen, depth)
            return None
        return "~" + msg

    def _present_fn(self, a, serial, screen, XY):
        """Hàm 'nút còn trên màn hình không' (ảnh hoặc màu COL) cho GONE."""
        b_ = dict(a, confirm=1)

        def present():
            q0 = getattr(self._tls, "quiet", False)
            self._tls.quiet = True
            try:
                if os.path.isfile(a.get("path", "")) and self._find_near(b_, serial, screen, 0, frames=1):
                    return True
            finally:
                self._tls.quiet = q0
            if a.get("color"):
                cx_, cy_ = XY(a["x"], a["y"])
                rgb = self._color_now(serial, screen, cx_, cy_)
                return rgb is not None and color_diff(rgb, a["color"]) <= int(a.get("ctol", 30))
            return False
        return present

    def _find_near(self, a, serial, screen, timeout, frames=3):
        """Tìm ảnh CHỈ quanh toạ độ của lệnh (giống TAP_IF của toolclick). Trả về (x, y, score) theo toạ độ máy.
        Không thấy → self._tls.last_best / last_reason cho biết vì sao (màn hình đen, ảnh nằm chỗ khác...)."""
        path = a.get("path", "")
        self._tls.last_best, self._tls.last_reason = 0.0, ""
        if not CV2_AVAILABLE:
            self._log("Bỏ qua: chạy thử nhận diện ảnh cần pip install opencv-python numpy")
            self._tls.last_reason = "chưa cài opencv-python"
            return None
        if not os.path.isfile(path):
            self._log(f"Không thấy ảnh mẫu: {path}")
            self._tls.last_reason = "thiếu file ảnh mẫu"
            return None
        paths = [path] + [q for q in (a.get("alts") or []) if q and os.path.isfile(q)]   # nhiều ảnh cho 1 nút
        try:
            sizes = [Image.open(q).size for q in paths]
        except Exception as e:
            self._tls.last_reason = f"không mở được ảnh mẫu ({e})"
            return None
        tw0, th0 = max(z[0] for z in sizes), max(z[1] for z in sizes)
        self._tls.last_used = os.path.basename(path)
        n_fr = 0
        real = get_screen_size(serial, 5.0) or screen       # độ phân giải có thể vừa bị PhoneWall đổi
        if real and screen and tuple(real) != tuple(screen):
            self._log(f"Màn hình máy đang {real[0]}x{real[1]} (khác {screen[0]}x{screen[1]} lúc bắt đầu) → dùng số mới")
            screen = real
        off = a.get("off") or [0, 0]
        x0, y0 = to_device(a, a["x"], a["y"], screen, serial, self._calib_on)          # điểm chạm
        x, y = to_device(a, a["x"] + off[0], a["y"] + off[1], screen, serial, self._calib_on)   # tâm ảnh mẫu
        odx, ody = x - x0, y - y0
        act_res = a.get("res") or screen
        tpl_res = a.get("tpl_res") or act_res
        t0 = time.time()
        best, reason, last_img = 0.0, "", None
        use_live = True
        while not self._test_stop.is_set():
            img = grab_screen(serial, fast=True, live=use_live)
            if img is None:
                reason = "không chụp được màn hình máy"
            elif screen and screen[0]:
                if (img.size[0] > img.size[1]) != (screen[0] > screen[1]):
                    reason = f"ảnh chụp {img.size[0]}x{img.size[1]} bị xoay so với máy {screen[0]}x{screen[1]}"
                last_img = img
                k = img.size[0] / float(screen[0])                 # ảnh chụp có thể nhỏ hơn màn thật (scrcpy)
                ratio = img.size[0] / float(tpl_res[0])            # thu/phóng ảnh mẫu theo máy
                rr = float(a.get("radius", 60)) * img.size[0] / float(act_res[0])
                big = float(a["scale"][1]) if a.get("scale") else 1.0      # SCALE: chừa chỗ cho cỡ to nhất
                tw, th = max(1, int(tw0 * ratio * big)), max(1, int(th0 * ratio * big))
                cx, cy = x * k, y * k
                bx1, by1 = max(0, int(cx - tw / 2 - rr)), max(0, int(cy - th / 2 - rr))
                bx2, by2 = min(img.size[0], int(cx + tw / 2 + rr) + 1), min(img.size[1], int(cy + th / 2 + rr) + 1)
                # vùng tìm sát mép màn hình → nới để vẫn chứa đủ ảnh mẫu
                if bx2 - bx1 < tw + 1:
                    bx1, bx2 = max(0, bx2 - tw - 1), min(img.size[0], bx1 + tw + 1)
                if by2 - by1 < th + 1:
                    by1, by2 = max(0, by2 - th - 1), min(img.size[1], by1 + th + 1)
                crop = img.crop((bx1, by1, bx2, by2))
                flat = False
                try:
                    lo, hi = crop.convert("L").getextrema()
                    flat = hi - lo < 8
                except Exception:
                    pass
                if flat:
                    reason = "vùng quanh điểm trên ảnh chụp toàn 1 màu (màn hình đen / chưa có hình)"
                    if use_live:
                        use_live = False                        # khung scrcpy đen → thử chụp bằng adb
                        continue
                else:
                    r = None
                    for edge_ in ((False, True) if a.get("edge") else (False,)):   # ảnh thường → đường viền
                        for q in paths:
                            rq = match_template(crop, q, ratio, edge=edge_, scales=a.get("scale"))
                            if rq is not None and (r is None or rq[0] > r[0]):
                                r = rq
                                self._tls.last_used = os.path.basename(q) + (" (viền)" if edge_ else "")
                        if r is not None and r[0] >= float(a.get("min_score", 0.75)):
                            break
                    if r is None:
                        reason = (f"ảnh mẫu {tw}x{th} lớn hơn vùng tìm {bx2 - bx1}x{by2 - by1} "
                                  f"(ảnh chụp {img.size[0]}x{img.size[1]})")
                    else:
                        sc, (mx, my, mw, mh) = r
                        best = max(best, sc)
                        fx, fy = bx1 + mx + mw / 2.0, by1 + my + mh / 2.0
                        if sc >= float(a.get("min_score", 0.75)) and abs(fx - cx) <= rr + 2 and abs(fy - cy) <= rr + 2:
                            hx, hy = int(fx / k) - odx, int(fy / k) - ody
                            if self._confirm_hit(a, serial, screen, hx, hy):
                                return hx, hy, sc
                            reason = f"chỉ thoáng qua, không giữ đủ {int(a.get('confirm', 1))} khung"
                        else:
                            reason = ""
            n_fr += 1
            if timeout <= 0:                     # TAP_IF: thử vài khung hình liên tiếp (hiệu ứng nhấp nháy)
                if n_fr >= max(1, frames):
                    break
                self._sleep(0.15)
                continue
            if time.time() - t0 > timeout:
                break
            self._sleep(0.4)
        if self._test_stop.is_set():
            return None
        # Không thấy quanh điểm → dò cả màn hình để biết ảnh có nằm chỗ khác không
        if not reason and last_img is not None and screen and screen[0]:
            k = last_img.size[0] / float(screen[0])
            r = match_template(last_img, path, last_img.size[0] / float(tpl_res[0]), edge=bool(a.get("edge")),
                               scales=a.get("scale"))
            if r:
                sc, (mx, my, mw, mh) = r
                gx, gy = int((mx + mw / 2.0) / k), int((my + mh / 2.0) / k)
                if sc >= float(a.get("min_score", 0.75)):
                    d = int(((gx - x) ** 2 + (gy - y) ** 2) ** 0.5)
                    reason = (f"ảnh có trên màn hình nhưng ở ({gx},{gy}), lệch {d}px khỏi điểm lệnh ({x},{y}) "
                              f"→ Sửa toạ độ hoặc tăng bán kính r")
                else:
                    reason = f"cả màn hình cũng không giống (cao nhất {sc:.2f}) → màn hình chưa tới bước này hoặc ảnh mẫu cũ"
        if not getattr(self._tls, "quiet", False):
            self._log(f"Không thấy {os.path.basename(path)} quanh ({x},{y}) — điểm cao nhất {best:.3f}"
                      + (f" — {reason}" if reason else ""))
        self._tls.last_best, self._tls.last_reason = best, reason
        return None

    def _run_script(self, path, serial, screen, depth):
        if not path:
            return
        if depth >= 4:
            self._log("Bỏ qua: gọi script lồng nhau quá sâu.")
            return
        if not os.path.isfile(path):
            self._log(f"Không thấy script: {path}")
            return
        self._log(f"→ Chạy script {os.path.basename(path)}")
        self._run_actions(parse_script_file(path), serial, screen, depth + 1)

    def _exec_one(self, a, serial, screen, depth):
        """Chạy 1 lệnh. Trả về None = ổn, chuỗi = lỗi (dừng), chuỗi bắt đầu '~' = cảnh báo (chạy tiếp)."""
        self._tls.sh_err = None
        try:
            r = self._exec_one_inner(a, serial, screen, depth)
        except Exception as e:
            return f"lỗi: {str(e)[:80]}"
        return r or getattr(self._tls, "sh_err", None)

    def _exec_one_inner(self, a, serial, screen, depth):
        t = a.get("type")

        def sh(*args):
            if getattr(self, "_fast_tap", False) and len(args) >= 4 and args[0] == "input" \
                    and args[1] in ("tap", "swipe"):
                link = scrcpy_link(serial, 0.5)            # ⚡ bấm qua scrcpy: không phải chờ adb khởi động 'input'
                if link is not None:
                    try:
                        v = [float(z) for z in args[2:]]
                        if args[1] == "tap":
                            ok = link.tap(v[0], v[1])
                        elif (v[0], v[1]) == (v[2], v[3]):
                            ok = link.tap(v[0], v[1], hold=(v[4] if len(v) > 4 else 800) / 1000.0)
                        else:
                            ok = link.swipe(v[0], v[1], v[2], v[3], int(v[4] if len(v) > 4 else 400))
                        if ok:
                            return subprocess.CompletedProcess(args, 0, "", "")
                    except Exception:
                        pass
            r = adb(serial, "shell", *[str(v) for v in args], timeout=20)
            if r.returncode != 0:
                self._tls.sh_err = "adb lỗi (máy mất kết nối?): " + ((r.stderr or r.stdout or "").strip()[:80])
            return r

        def XY(x, y):
            return to_device(a, x, y, screen, serial, self._calib_on)

        if t == "tap":
            sh("input", "tap", *XY(a["x"], a["y"]))
        elif t == "tap_random":
            pts = a.get("points") or []
            if pts:
                p = random.choice(pts)
                sh("input", "tap", *XY(p[0], p[1]))
        elif t == "swipe":
            x1, y1 = XY(a["x1"], a["y1"])
            x2, y2 = XY(a["x2"], a["y2"])
            sh("input", "swipe", x1, y1, x2, y2, a.get("dur", 400))
        elif t == "long_press":
            x, y = XY(a["x"], a["y"])
            sh("input", "swipe", x, y, x, y, a.get("ms", 800))
        elif t == "sleep":
            self._sleep(a.get("ms", 1000) / 1000.0)
        elif t == "wait_r":
            self._sleep(random.uniform(float(a.get("min", 0.5)), float(a.get("max", 1.5))))
        elif t == "key":
            sh("input", "keyevent", keycode_of(a.get("key", "BACK")))
        elif t == "text":
            txt = a.get("text", "")
            if any(ord(ch) > 127 for ch in txt):
                self._log("Lưu ý: 'adb input text' không gõ được tiếng Việt có dấu / emoji.")
            sh("input", "text", adb_text_escape(txt))
        elif t in AT_TYPES:
            name = os.path.basename(a.get("path", ""))
            if not os.path.isfile(a.get("path", "")):
                return f"thiếu ảnh mẫu {name}"
            wait_s = float(a.get("timeout", 10)) if t == "wait_tap_if" else 0
            if a.get("still"):                     # chờ hiệu ứng / chuyển cảnh dừng rồi mới tìm
                off_ = a.get("off") or [0, 0]
                sx_, sy_ = XY(a["x"] + off_[0], a["y"] + off_[1])
                rad_ = float(a.get("radius", 60)) * (screen[0] / float((a.get("res") or screen)[0])) + 60
                ok_s, d_s, w_s = self._wait_still(serial, screen, sx_, sy_, rad_, max(3.0, min(8.0, wait_s or 3.0)))
                self._log(f"{'Màn hình đứng yên' if ok_s else 'Chờ đứng yên quá lâu (vẫn tìm tiếp)'} sau {w_s:.1f}s ({d_s:.1f}% đổi)")
            col_hit = None
            if a.get("color"):                     # ảnh HOẶC màu: cái nào đúng trước thì bấm
                end = time.time() + wait_s
                cx_, cy_ = XY(a["x"], a["y"])
                n_c = int(a.get("confirm", 1) or 1)

                def col_ok():
                    rgb_ = self._color_now(serial, screen, cx_, cy_)
                    return rgb_ is not None and color_diff(rgb_, a["color"]) <= int(a.get("ctol", 30)), rgb_
                found = None
                while True:
                    ok_c, rgb = col_ok()                 # 1) màu tại điểm chạm (nhanh) → 2) ảnh → 3) viền
                    if ok_c:
                        for _ in range(n_c - 1):         # CONFIRM: màu phải giữ vài khung
                            self._sleep(0.1)
                            if not col_ok()[0]:
                                ok_c = False
                                break
                        if ok_c:
                            col_hit = (cx_, cy_, color_diff(rgb, a["color"]))
                            break
                    found = self._find_near(a, serial, screen, 0, frames=1)
                    if found:
                        break
                    if self._test_stop.is_set() or time.time() >= end:
                        break
                    self._sleep(0.4)
            else:
                found = self._find_near(a, serial, screen, wait_s)
            if t == "if_img_at":
                ok_ = bool(found or col_hit)
                self._log(f"{'CÓ' if found else ('ĐÚNG MÀU' if col_hit else 'KHÔNG có')} {name} quanh ({a['x']},{a['y']})")
                self._run_script(a.get("then") if ok_ else a.get("else"), serial, screen, depth)
            elif col_hit:
                self._log(f"ĐÚNG MÀU #{a['color']} (lệch {col_hit[2]}) tại điểm bấm → tap ({col_hit[0]},{col_hit[1]})")
                sh("input", "tap", col_hit[0], col_hit[1])
                return self._wait_gone(a, serial, screen, depth, sh, col_hit[0], col_hit[1],
                                       self._present_fn(a, serial, screen, XY))
            elif found:
                tx, ty = XY(a["x"], a["y"]) if a.get("exact") else (found[0], found[1])
                used = getattr(self._tls, "last_used", name)
                lead_txt = ""
                if a.get("lead") and not a.get("exact"):     # vật đang chạy → đo vận tốc, bấm đón đầu
                    t1 = time.time()
                    self._sleep(0.1)
                    f2 = self._find_near(a, serial, screen, 0, frames=1)
                    if f2:
                        dt = max(0.05, time.time() - t1)
                        vx, vy = (f2[0] - found[0]) / dt, (f2[1] - found[1]) / dt
                        tx, ty = f2[0], f2[1]
                        if abs(vx) + abs(vy) > 20:
                            lt = float(a["lead"]) / 1000.0
                            tx, ty = int(tx + vx * lt), int(ty + vy * lt)
                            lead_txt = f" (đón đầu {a['lead']}ms, tốc độ {vx:+.0f},{vy:+.0f} px/s)"
                    tx = max(0, min(int(screen[0]) - 1, tx))
                    ty = max(0, min(int(screen[1]) - 1, ty))
                self._log(f"Thấy {used} ({found[2]:.3f}) → tap ({tx},{ty}){lead_txt}")
                sh("input", "tap", tx, ty)
                return self._wait_gone(a, serial, screen, depth, sh, tx, ty, self._present_fn(a, serial, screen, XY))
            elif a.get("fallback") and t in ("tap_if", "wait_tap_if") and not self._test_stop.is_set():
                tx, ty = XY(a["x"], a["y"])
                self._log(f"Không thấy {name} → vẫn bấm toạ độ ({tx},{ty})")
                sh("input", "tap", tx, ty)
                return f"~không thấy {name} → đã bấm theo toạ độ"
            else:
                self._log(f"Không thấy {name} quanh ({a['x']},{a['y']}) → không chạm")
                if t == "wait_tap_if" and a.get("fail"):
                    self._run_script(a["fail"], serial, screen, depth)
                elif t == "wait_tap_if" and not self._test_stop.is_set():
                    best = getattr(self._tls, "last_best", 0.0)
                    why = getattr(self._tls, "last_reason", "")
                    return (f"chờ {float(a.get('timeout', 10)):g}s không thấy {name} (khớp cao nhất {best:.2f} < "
                            f"{float(a.get('min_score', 0.75)):.2f})"
                            + (f": {why}" if why else " → chuột phải dòng này: 📷 Lấy lại ảnh mẫu"))
                else:
                    return f"~không thấy {name} (bỏ qua)"
        elif t in ("find_tap", "wait_tap"):
            timeout = 0 if t == "find_tap" else (a.get("timeout") or 60)
            if not os.path.isfile(a.get("path", "")):
                return f"thiếu ảnh mẫu {os.path.basename(a.get('path', ''))}"
            found = self._find_on_screen(serial, a.get("path", ""), float(a.get("min_score", 0.65)), timeout)
            if found:
                self._log(f"Thấy {os.path.basename(a.get('path', ''))} ({found[2]:.3f}) → tap ({found[0]},{found[1]})")
                sh("input", "tap", found[0], found[1])
            elif self._test_stop.is_set():
                return None
            elif t == "wait_tap":
                return f"chờ {timeout}s không thấy {os.path.basename(a.get('path', ''))} trên màn hình"
            else:
                return f"~không thấy {os.path.basename(a.get('path', ''))} (bỏ qua)"
        elif t in ("find_include", "if_img"):
            found = self._find_on_screen(serial, a.get("path", ""), float(a.get("min_score", 0.65)), 0)
            if t == "find_include":
                script = a.get("success") if found else a.get("fail")
            else:
                script = a.get("then") if found else a.get("else")
            self._log(f"{'THẤY' if found else 'KHÔNG thấy'} {os.path.basename(a.get('path', ''))}")
            self._run_script(script, serial, screen, depth)
        elif t == "wait_still":
            x, y = XY(a["x"], a["y"])
            rad = float(a.get("radius", 0) or 0) * (screen[0] / float((a.get("res") or screen)[0]))
            ok_s, d_s, w_s = self._wait_still(serial, screen, x, y, rad, float(a.get("timeout", 5)), float(a.get("thr", 0.1)))
            self._log(f"WAIT_STILL: {'đứng yên' if ok_s else 'hết giờ vẫn còn động → chạy tiếp'} sau {w_s:.1f}s ({d_s:.1f}% đổi)")
        elif t == "tap_motion":
            if not CV2_AVAILABLE:
                return "cần pip install opencv-python numpy"
            x, y = XY(a["x"], a["y"])
            k_ = screen[0] / float((a.get("res") or screen)[0])
            rad = float(a.get("radius", 200)) * k_
            area = float(a.get("area", 150)) * k_ * k_
            end = time.time() + float(a.get("timeout", 5))
            m1 = None
            while not self._test_stop.is_set():
                m1 = self._find_motion(serial, screen, x, y, rad, area)
                if m1 or time.time() >= end:
                    break
                self._sleep(0.1)
            if self._test_stop.is_set():
                return None
            if m1:
                tx, ty = m1[0], m1[1]
                lead_txt = ""
                if a.get("lead"):
                    m2 = self._find_motion(serial, screen, x, y, rad, area)
                    if m2 and m2[3] > m1[3]:
                        dt = m2[3] - m1[3]
                        vx, vy = (m2[0] - m1[0]) / dt, (m2[1] - m1[1]) / dt
                        tx, ty = int(m2[0] + vx * a["lead"] / 1000.0), int(m2[1] + vy * a["lead"] / 1000.0)
                        lead_txt = f" (đón đầu {a['lead']}ms, tốc độ {vx:+.0f},{vy:+.0f} px/s)"
                tx = max(0, min(int(screen[0]) - 1, tx))
                ty = max(0, min(int(screen[1]) - 1, ty))
                self._log(f"TAP_MOTION: vật động ~{m1[2]}px² → tap ({tx},{ty}){lead_txt}")
                sh("input", "tap", tx, ty)
            elif a.get("fallback"):
                self._log(f"TAP_MOTION: không thấy gì chuyển động → vẫn bấm toạ độ ({x},{y})")
                sh("input", "tap", x, y)
                return "~không thấy chuyển động → đã bấm theo toạ độ"
            elif a.get("fail"):
                self._run_script(a["fail"], serial, screen, depth)
            else:
                return f"~{float(a.get('timeout', 5)):g}s không thấy gì chuyển động quanh ({x},{y}) (bỏ qua)"
        elif t == "tap_color":
            x, y = XY(a["x"], a["y"])
            col, tol = a.get("color", "000000"), int(a.get("tol", 30))
            timeout = float(a.get("timeout", 0) or 0)
            end = time.time() + timeout
            best, rgb = 999, None
            while True:
                rgb_ = self._color_now(serial, screen, x, y)
                if rgb_ is not None:
                    rgb = rgb_
                    dif = color_diff(rgb, col)
                    best = min(best, dif)
                    if dif <= tol:
                        self._log(f"Đúng màu #{col} tại ({x},{y}) (lệch {dif}) → tap")
                        sh("input", "tap", x, y)
                        return None
                if self._test_stop.is_set() or time.time() >= end:
                    break
                self._sleep(0.4)
            seen = f"#{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X}" if rgb else "?"
            if self._test_stop.is_set():
                return None
            if a.get("fallback"):
                self._log(f"Màu tại ({x},{y}) = {seen}, cần #{col} ±{tol} → vẫn bấm theo toạ độ")
                sh("input", "tap", x, y)
                return f"~sai màu ({seen}, lệch {best}) → đã bấm theo toạ độ"
            if a.get("fail") and timeout > 0:
                self._run_script(a["fail"], serial, screen, depth)
                return None
            if timeout > 0:
                return f"chờ {timeout:g}s không thấy màu #{col} tại ({x},{y}) — đang là {seen}, lệch {best} > {tol}"
            return f"~sai màu tại ({x},{y}): {seen} ≠ #{col} (bỏ qua)"
        elif t == "pixel_if":
            img = grab_screen(serial)
            if img is None:
                self._log("Không chụp được màn hình để kiểm tra màu.")
                return "không chụp được màn hình"
            x, y = XY(a["x"], a["y"])
            x, y = min(x, img.size[0] - 1), min(y, img.size[1] - 1)
            rgb = img.getpixel((x, y))
            ok = color_match(rgb, a.get("color", "000000"), int(a.get("tol", 20)))
            self._log(f"Màu tại ({x},{y}) = #{rgb[0]:02X}{rgb[1]:02X}{rgb[2]:02X} → {'ĐÚNG' if ok else 'KHÔNG đúng'}")
            self._run_script(a.get("then") if ok else a.get("else"), serial, screen, depth)
        elif t in ("tap_colors", "if_colors", "screen_def", "wait_screen", "screen_switch", "app", "pinch"):
            return self._exec_new(a, serial, screen, depth, sh, XY)
        elif t == "include":
            self._run_script(a.get("path"), serial, screen, depth)
        elif t in ("notify_after", "watch_tap"):
            self._log(f"Bỏ qua {t.upper()} khi chạy thử (chỉ có tác dụng trong toolclick).")
        elif t in ("on_fail", "state_max", "state_watch"):
            if depth > 0:
                self._log(f"{t.upper()} chỉ có tác dụng trong script chính (đang ở script con → bỏ qua)")
        elif t == "raw":
            self._log(f"Bỏ qua dòng không nhận dạng: {a.get('line', '')}")

    # ------------------------------------------------------------------
    # Nhiều máy: chọn máy / thử template trên tất cả / chạy thử nhiều máy / so máy khác
    # ------------------------------------------------------------------
    def _all_devices(self):
        devs = list(getattr(self, "_devs", []) or [])
        nums = device_numbers(devs)
        return sorted(devs, key=lambda d: nums.get(d, 10 ** 6)), nums

    def _dev_label(self, serial, nums=None):
        nums = nums or device_numbers(getattr(self, "_devs", []) or [serial])
        nick = get_nickname(serial)
        model = _MODEL.get(serial, "")
        return (f"#{nums.get(serial, '?')} {nick or serial[:12]}" + (f" · {model}" if model else "")
                + f"  ({serial})")

    def _prefetch_models(self, devs, done=None):
        def work():
            for s in devs:
                device_model(s)
            if done:
                self.after(0, done)
        threading.Thread(target=work, daemon=True).start()

    def _pick_devices(self, title, hint, preselect=None, multi=True):
        """Hộp chọn máy (Ctrl/Shift chọn nhiều). Trả về list serial (rỗng = huỷ)."""
        devs, nums = self._all_devices()
        if not devs:
            messagebox.showwarning("Chưa có máy", "Bấm Refresh để quét máy trước.")
            return []
        win = tk.Toplevel(self)
        win.title(title)
        win.geometry("640x520")
        win.transient(self)
        win.grab_set()
        ttk.Label(win, text=hint, wraplength=610, justify="left").pack(anchor="w", padx=10, pady=6)
        lb = tk.Listbox(win, selectmode="extended" if multi else "browse", font=("Consolas", 10),
                        exportselection=False)
        lb.pack(fill="both", expand=True, padx=10)

        def fill():
            sel = set(lb.curselection())
            lb.delete(0, "end")
            for i, s in enumerate(devs):
                lb.insert("end", self._dev_label(s, nums))
                if i in sel:
                    lb.selection_set(i)
        fill()
        for i, s in enumerate(devs):
            if preselect and s in preselect:
                lb.selection_set(i)
        self._prefetch_models(devs, lambda: _alive(win) and fill())

        bar = ttk.Frame(win)
        bar.pack(fill="x", padx=10, pady=4)
        if multi:
            ttk.Button(bar, text="Chọn hết", command=lambda: lb.selection_set(0, "end")).pack(side="left", padx=2)
            ttk.Button(bar, text="Bỏ chọn", command=lambda: lb.selection_clear(0, "end")).pack(side="left", padx=2)

            def one_per_model():
                lb.selection_clear(0, "end")
                seen = set()
                for i, s in enumerate(devs):
                    m = _MODEL.get(s) or s
                    if m not in seen:
                        seen.add(m)
                        lb.selection_set(i)
            ttk.Button(bar, text="Mỗi dòng máy 1 máy", command=one_per_model).pack(side="left", padx=2)
        out = []

        def ok():
            out.extend(devs[i] for i in lb.curselection())
            win.destroy()
        ttk.Button(bar, text="OK", command=ok).pack(side="right", padx=2)
        ttk.Button(bar, text="Huỷ", command=win.destroy).pack(side="right", padx=2)
        lb.bind("<Double-Button-1>", lambda e: ok())
        self.wait_window(win)
        return out

    # ---------- 1. Thử template trên tất cả máy
    def test_template_all(self):
        if not CV2_AVAILABLE:
            messagebox.showwarning("Thiếu OpenCV", "Chức năng này cần:\n\npip install opencv-python numpy")
            return
        path, min_score = None, 0.65
        idx = self._sel_actions()
        if idx:
            a = self.actions[idx[0]]
            if a.get("type") in IMAGE_TYPES and a.get("path"):
                path, min_score = a["path"], float(a.get("min_score", 0.65))
        if not path or not os.path.isfile(path):
            path = self._ask_image("Chọn ảnh template để thử trên tất cả máy")
            if not path:
                return
        devs, nums = self._all_devices()
        if not devs:
            messagebox.showwarning("Chưa có máy", "Bấm Refresh để quét máy trước.")
            return
        src_w = self.screen_w or 0                     # độ rộng màn hình lúc cắt mẫu (máy đang chọn)

        win = tk.Toplevel(self)
        win.title(f"🔍 {os.path.basename(path)} trên {len(devs)} máy (ngưỡng {min_score})")
        win.geometry("760x560")
        cols = ("may", "diem", "kq", "vitri")
        tv = ttk.Treeview(win, columns=cols, show="headings", height=18)
        for c, t, w in (("may", "Máy", 330), ("diem", "Điểm", 70), ("kq", "Kết quả", 150), ("vitri", "Tâm (x,y)", 120)):
            tv.heading(c, text=t)
            tv.column(c, width=w, anchor="w" if c == "may" else "center")
        tv.tag_configure("bad", background="#ffd6d6")
        tv.tag_configure("ok", background="#d9f7d9")
        tv.tag_configure("err", background="#eeeeee")
        tv.pack(fill="both", expand=True, padx=8, pady=6)
        status = tk.StringVar(value=f"Đang chụp {len(devs)} máy...")
        ttk.Label(win, textvariable=status).pack(anchor="w", padx=8)
        ttk.Label(win, text="Double-click 1 dòng → mở 👁 So máy khác cho máy đó", foreground="gray").pack(anchor="w", padx=8)
        rows = {}
        for s in devs:
            rows[s] = tv.insert("", "end", values=(self._dev_label(s, nums), "…", "đang chụp", ""))
        results = {}
        sem = threading.Semaphore(6)                   # chụp tối đa 6 máy một lúc cho USB đỡ nghẽn

        def show(serial, score, verdict, pos, tag):
            if not _alive(win):
                return
            tv.item(rows[serial], values=(self._dev_label(serial, nums), score, verdict, pos), tags=(tag,))
            results[serial] = (score, tag)
            if len(results) == len(devs):
                bad = [s for s, (_, t) in results.items() if t != "ok"]
                status.set(f"Xong: {len(devs) - len(bad)}/{len(devs)} máy tìm thấy"
                           + (f" — {len(bad)} máy KHÔNG thấy (dòng đỏ/xám)" if bad else " ✔"))
                ordered = sorted(devs, key=lambda d: (results[d][1] == "ok", str(results[d][0])))
                for k, d in enumerate(ordered):       # máy hỏng lên đầu
                    tv.move(rows[d], "", k)

        def work(serial):
            with sem:
                img = grab_screen(serial, fast=True)
            if img is None:
                self.after(0, show, serial, "-", "không chụp được", "", "err")
                return
            ratio = img.size[0] / float(src_w) if src_w else 1.0
            r = match_template(img, path, ratio)
            if r is None:
                self.after(0, show, serial, "-", "lỗi ảnh mẫu", "", "err")
                return
            score, (x, y, w, h) = r
            ok = score >= min_score
            self.after(0, show, serial, f"{score:.3f}", "✔ thấy" if ok else "✘ KHÔNG thấy",
                       f"({x + w // 2},{y + h // 2})" if ok else "", "ok" if ok else "bad")

        for s in devs:
            threading.Thread(target=work, args=(s,), daemon=True).start()

        def on_dbl(e):
            item = tv.focus()
            for s, it in rows.items():
                if it == item:
                    self.open_compare(s)
        tv.bind("<Double-Button-1>", on_dbl)

    # ---------- 4. Chạy thử trên nhiều máy
    def test_multi(self):
        if not self.actions:
            self.info_label.config(text="Chưa có lệnh để chạy.")
            return
        if any(t.is_alive() for t in self._multi_threads) or (self._test_thread and self._test_thread.is_alive()):
            self.info_label.config(text="Đang chạy thử rồi. Bấm ■ Dừng để dừng.")
            return
        idx = self._sel_actions()
        part = messagebox.askyesnocancel("Chạy thử nhiều máy",
                                         "Chạy TẤT CẢ lệnh?\n\nYes = tất cả lệnh\nNo = chỉ các dòng đang chọn"
                                         if idx else "Chạy tất cả lệnh trên nhiều máy?")
        if part is None or (not idx and part is False):
            return
        acts = copy.deepcopy(self.actions if part else [self.actions[i] for i in idx])
        devs = self._pick_devices(
            "▶ Chạy thử trên nhiều máy",
            "Chọn máy chạy thử (gợi ý: bấm «Mỗi dòng máy 1 máy» để thử 1 S9 + 1 S9+ + 1 Note 8).\n"
            "Các máy chạy CÙNG LÚC. Bấm ■ Dừng để dừng tất cả.",
            preselect=[self.serial] if self.serial else None)
        if not devs:
            return
        self._calib_on = bool(self.calib_var.get())
        self._test_stop.clear()
        _, nums = self._all_devices()

        win = tk.Toplevel(self)
        win.title(f"▶ Chạy thử trên {len(devs)} máy")
        win.geometry("900x560")
        top = ttk.Frame(win)
        top.pack(fill="x", padx=8, pady=4)
        state = {s: tk.StringVar(value="đang chạy...") for s in devs}
        for k, s in enumerate(devs):
            ttk.Label(top, text=self._dev_label(s, nums), width=58).grid(row=k, column=0, sticky="w")
            ttk.Label(top, textvariable=state[s], width=40).grid(row=k, column=1, sticky="w")
        txt = tk.Text(win, font=("Consolas", 9), wrap="none")
        txt.pack(fill="both", expand=True, padx=8, pady=4)
        ttk.Button(win, text="■ Dừng tất cả", command=self.stop_test).pack(pady=4)

        def sink_for(serial):
            tag = f"#{nums.get(serial, '?')}"

            def sink(msg):
                line = f"{time.strftime('%H:%M:%S')} [{tag}] {msg}"
                self.after(0, lambda: _alive(win) and (txt.insert("end", line + "\n"), txt.see("end")))
                self.after(0, lambda: state[serial].set(msg[:60]))
            return sink

        def run(serial):
            self._tls.sink = sink_for(serial)
            try:
                screen = get_screen_size(serial) or (self.screen_w, self.screen_h)
                self._log(f"▶ bắt đầu ({screen[0]}x{screen[1]}, model {device_model(serial) or '?'})")
                if self._run_multi_guarded(acts, serial, screen) is not False:
                    self._log("■ đã dừng" if self._test_stop.is_set() else "✔ xong")
            except Exception as e:
                self._log(f"✘ lỗi: {e}")

        self._multi_threads = [threading.Thread(target=run, args=(s,), daemon=True) for s in devs]
        for t in self._multi_threads:
            t.start()

    def _run_multi_guarded(self, acts, serial, screen):
        """Nhiều máy: mỗi máy có ON_FAIL + STATE_MAX / STATE_WATCH riêng (giống toolclick); máy này kẹt không làm dừng máy khác."""
        self.__dict__.setdefault("_states", {}).pop(serial, None)
        of = next((q for q in acts if q.get("type") == "on_fail" and q.get("fail")), None)
        if not of and not any(q.get("type") == "state_max" for q in acts):
            self._run_actions(acts, serial, screen, 0)       # không có nhánh thoát → chạy như cũ (lỗi vẫn chạy tiếp)
            return True
        ctl = {"on": True, "pause": False, "multi": True, "kick": None, "sink": getattr(self._tls, "sink", None)}
        self._tls.ctl, self._tls.guard = ctl, True
        threading.Thread(target=self._state_watchdog, args=(acts, serial, screen, ctl), daemon=True).start()
        streak, times = 0, int(of.get("times", 3)) if of else 0
        try:
            while not self._test_stop.is_set():
                self._tls.err = None
                self._run_actions(acts, serial, screen, 0)
                err = self._tls.err or ((None, ctl["kick"]) if ctl.get("kick") else None)
                if not err or self._test_stop.is_set():
                    break
                step, msg = err
                msg = str(msg).replace("lỗi: ⏰", "⏰")
                where = f"bước #{step + 1}: " if step is not None else ""
                if of and streak < times:
                    streak += 1
                    ctl["pause"] = True                      # luồng canh nghỉ khi đang phục hồi
                    self._log(f"🛟 Lỗi {where}{msg} → chạy {os.path.basename(of['fail'])} rồi chạy lại từ đầu "
                              f"(lần {streak}/{times})")
                    self._state_to("LỖI", "", serial)
                    ctl["kick"] = None
                    try:
                        self._run_script(of["fail"], serial, screen, 1)
                    finally:
                        st_ = self.__dict__.setdefault("_states", {})
                        st_[serial] = ((st_.get(serial) or ("LỖI", 0))[0], time.time())
                        ctl["kick"] = None
                        ctl["pause"] = False
                    continue
                self._log(f"⛔ Dừng máy này: {where}{msg}" + (f" (đã phục hồi {streak} lần vẫn lỗi)" if of else ""))
                return False
            return True
        finally:
            ctl["on"] = False
            self._tls.ctl, self._tls.guard = None, False

    # ---------- 2. So máy khác: xem điểm đã ghi vẽ lên màn hình máy khác
    def open_compare(self, serial=None):
        if self._compare is not None and self._compare.winfo_exists():
            if serial:
                self._compare.set_device(serial)
            self._compare.lift()
            return
        if not serial:
            picked = self._pick_devices("👁 So máy khác", "Chọn 1 máy (thường là khác dòng với máy đang ghi) để xem "
                                        "các điểm đã ghi rơi vào đâu trên màn hình máy đó.", multi=False)
            if not picked:
                return
            serial = picked[0]
        self._compare = CompareWindow(self, serial)

    # ------------------------------------------------------------------
    # Copy / Paste / Sửa / Xóa / Di chuyển
    # ------------------------------------------------------------------
    def _on_rec_img_toggle(self):
        """Bật 📷 Kèm ảnh giữa lúc đang ghi → cần màn hình cập nhật liên tục để có khung TRƯỚC lúc bấm."""
        if self.rec_img_var.get() and self._recording and not self.auto_var.get():
            self.auto_var.set(True)
            self._toggle_auto()
        if self._recording:
            self.info_label.config(text="📷 Kèm ảnh: " + ("BẬT — cú bấm tiếp theo sẽ có ảnh mẫu" if self.rec_img_var.get()
                                                         else "TẮT — cú bấm tiếp theo chỉ ghi toạ độ"))

    def image_for_last_tap(self):
        """Đang ghi không kèm ảnh → gắn ảnh mẫu cho cú TAP vừa ghi (lấy khung hình ngay trước lúc bấm)."""
        last = getattr(self, "_last_tap", None)
        if not last or not any(a is last[0] for a in self.actions):
            self.info_label.config(text="Chưa có TAP nào vừa ghi (không kèm ảnh). Với dòng cũ: chuột phải → 📷 Thêm ảnh mẫu.")
            return
        a, tp = last
        i = next(k for k, b in enumerate(self.actions) if b is a)
        kind = "tap_if" if self.rec_kind_var.get() == "TAP_IF" else "wait_tap_if"
        new = self._tap_with_image(dict(a), tp, kind, max(40, self._int(self.rec_box_var, 120)))
        if new.get("type") == "tap":
            self.info_label.config(text="Chỗ bấm là vùng trơn (1 màu) → không làm ảnh mẫu được, giữ TAP.")
            return
        new["res"] = a.get("res") or [self.screen_w, self.screen_h]
        self.actions[i] = new
        self._last_tap = None
        self._refresh_list(select=[i])
        self.info_label.config(text=f"📷 Đã gắn ảnh mẫu cho dòng {i + 1} ({describe_action(new)[:60]})")

    def recapture_template(self):
        """Ảnh mẫu cũ chụp nhầm khung / dính nền thay đổi → cắt lại quanh điểm bấm từ màn hình đang hiện."""
        idx = [i for i in self._sel_actions() if self.actions[i].get("type") in AT_TYPES + ("tap",)]
        if not idx:
            self.info_label.config(text="Chọn dòng TAP / TAP_IF / WAIT_TAP_IF / IF_IMG_AT muốn thêm / lấy lại ảnh mẫu.")
            return
        if self.original_img is None:
            messagebox.showinfo("Chưa có ảnh", "Chụp màn hình (hoặc bật Xem trực tiếp) trước, "
                                               "và để máy đang ở đúng màn hình có nút cần bấm.")
            return
        box = simpledialog.askinteger("Lấy lại ảnh mẫu",
                                      "Cỡ ảnh mẫu (px, vuông quanh điểm bấm).\n"
                                      "Nhỏ hơn = ít dính nền chuyển động (nên 60–90 cho nút như OK).",
                                      initialvalue=80, minvalue=24, maxvalue=400, parent=self)
        if not box:
            return
        img = self.original_img
        sw, sh = img.size
        done = 0
        for i in idx:
            a = self.actions[i]
            x, y = scale_xy(a.get("res"), (sw, sh), a["x"], a["y"])
            h = box // 2
            x1, y1, x2, y2 = max(0, x - h), max(0, y - h), min(sw, x + h), min(sh, y + h)
            if x2 - x1 < 16 or y2 - y1 < 16:
                continue
            path = os.path.join(self.templates_dir, f"re_{time.strftime('%m%d_%H%M%S')}_{i + 1:03d}.png")
            try:
                img.crop((x1, y1, x2, y2)).save(path, "PNG")
            except Exception as e:
                messagebox.showerror("Lỗi", str(e))
                return
            if a.get("type") == "tap":                    # TAP thường → lệnh ảnh + toạ độ
                kind = "tap_if" if self.rec_kind_var.get() == "TAP_IF" else "wait_tap_if"
                a = {"type": kind, "x": a["x"], "y": a["y"], "res": a.get("res") or [sw, sh], "radius": 60,
                     "min_score": 0.75, "exact": False, "note": "thêm ảnh"}
                if kind == "wait_tap_if":
                    a.update(timeout=self._int(self.rec_wait_var, 10), fail="")
                if getattr(self, "rec_fb_var", None) and self.rec_fb_var.get():
                    a["fallback"] = True
                self.actions[i] = a
            a["path"] = os.path.abspath(path)
            a["tpl_res"] = [sw, sh]
            a.pop("off", None)
            ccx, ccy = (x1 + x2) // 2, (y1 + y2) // 2        # ô sát mép bị cắt → tâm ảnh lệch khỏi điểm bấm
            if (ccx, ccy) != (x, y):
                rs = a.get("res") or [sw, sh]
                a["off"] = [int(round((ccx - x) * rs[0] / float(sw))), int(round((ccy - y) * rs[1] / float(sh)))]
            done += 1
        self._refresh_list(select=idx)
        self.info_label.config(text=f"Đã lấy lại ảnh mẫu cho {done} dòng (cỡ {box}px). Bấm ▶ Mục chọn để thử.")
        at_idx = [i for i in idx if self.actions[i].get("type") in AT_TYPES and os.path.isfile(self.actions[i].get("path", ""))]
        if at_idx and getattr(self, "anim_auto_var", None) is not None and self.anim_auto_var.get():
            self._capture_frames_for(at_idx, prefix=f"📷 Lấy lại {done} ảnh mẫu · 📸 ")   # nút động → khung + mặt nạ + SCALE

    def view_template(self):
        idx = [i for i in self._sel_actions() if self.actions[i].get("path")]
        if not idx:
            self.info_label.config(text="Chọn dòng có ảnh mẫu (WAIT_TAP_IF / TAP_IF / FIND_TAP...).")
            return
        a = self.actions[idx[0]]
        path = a.get("path", "")
        try:
            img = Image.open(path).convert("RGB")
        except Exception as e:
            messagebox.showerror("Ảnh mẫu", f"Không mở được {path}\n{e}")
            return
        win = tk.Toplevel(self)
        win.title(f"Ảnh mẫu dòng {idx[0] + 1}: {os.path.basename(path)}")
        k = max(1, min(4, 320 // max(img.size)))
        big = img.resize((img.size[0] * k, img.size[1] * k), RS_NEAREST)
        ph = ImageTk.PhotoImage(big)
        lab = tk.Label(win, image=ph)
        lab.image = ph
        lab.pack(padx=8, pady=8)
        ttk.Label(win, text=f"{img.size[0]}x{img.size[1]}px · {path}\n"
                            "Ảnh phải giống phần màn hình NGAY TRƯỚC lúc bấm. Nếu thấy màn hình khác, "
                            "lính / hiệu ứng chuyển động → chuột phải: 📷 Lấy lại ảnh mẫu (cỡ 60) "
                            "hoặc 🎯 Bỏ ảnh → TAP thường.", wraplength=420).pack(padx=8, pady=(0, 8))

    def toggle_fallback(self):
        idx = [i for i in self._sel_actions() if self.actions[i].get("type") in ("tap_if", "wait_tap_if")]
        if not idx:
            self.info_label.config(text="Chọn dòng WAIT_TAP_IF / TAP_IF (giữ Ctrl để chọn nhiều, Ctrl+A chọn hết).")
            return
        on = not all(self.actions[i].get("fallback") for i in idx)
        for i in idx:
            if on:
                self.actions[i]["fallback"] = True
            else:
                self.actions[i].pop("fallback", None)
        self._refresh_list(select=idx)
        self.info_label.config(text=f"{'BẬT' if on else 'TẮT'} 'không thấy ảnh vẫn bấm toạ độ' cho {len(idx)} dòng.")

    def image_to_tap(self):
        """Lệnh ảnh / màu (+ toạ độ) → TAP thường đúng toạ độ đó. Không chọn dòng nào → hỏi đổi cả script."""
        kinds = ("tap_if", "wait_tap_if", "find_tap", "wait_tap", "tap_color", "tap_colors")
        sel = self._sel_actions()
        pool = sel
        if not sel:
            n_all = sum(1 for a in self.actions if a.get("type") in kinds and "x" in a)
            if not n_all or not messagebox.askyesno(
                    "Đổi sang chỉ toạ độ", f"Chưa chọn dòng nào.\n\nĐổi CẢ {n_all} lệnh ảnh / màu trong script thành "
                                          "TAP thường theo toạ độ?\n(↶ Hoàn tác được)"):
                if not n_all:
                    self.info_label.config(text="Không có lệnh ảnh / màu có toạ độ để đổi.")
                return
            pool = range(len(self.actions))
        idx = [i for i in pool if self.actions[i].get("type") in kinds and "x" in self.actions[i]]
        skipped = sum(1 for i in pool if self.actions[i].get("type") == "if_img_at")
        if not idx:
            self.info_label.config(text="Chọn dòng WAIT_TAP_IF / TAP_IF / MÀU → bấm có toạ độ muốn đổi thành TAP."
                                   + (" (IF_IMG_AT là lệnh rẽ nhánh, không đổi được thành TAP)" if skipped else ""))
            return
        added = restored = 0
        for i in sorted(idx, reverse=True):
            a = self.actions[i]
            waited = a.get("type") in ("wait_tap_if", "wait_tap") or \
                (a.get("type") in ("tap_color", "tap_colors") and a.get("timeout"))
            new = {"type": "tap", "x": a["x"], "y": a["y"],
                   "note": "từ màu" if a.get("type") in ("tap_color", "tap_colors") else "từ ảnh"}
            if a.get("res"):
                new["res"] = a["res"]
            self.actions[i] = new
            if not waited:
                continue
            # lệnh ảnh / màu tự chờ màn hình; TAP thường thì cần SLEEP đủ lâu trước nó
            prev = self.actions[i - 1] if i > 0 else None
            if prev and prev.get("type") == "sleep" and prev.get("rec_ms"):
                prev["ms"] = int(prev.pop("rec_ms"))           # trả lại thời gian chờ thật lúc ghi
                restored += 1
            elif prev and prev.get("type") == "sleep" and prev.get("ms", 0) < 1500:
                prev["ms"] = 2000                              # SLEEP ngắn (300ms) → 2 giây cho màn hình kịp hiện
                added += 1
            elif not (prev and prev.get("type") in ("sleep", "wait_r")):
                self.actions.insert(i, {"type": "sleep", "ms": 2000})
                added += 1
        self._refresh_list()
        self.info_label.config(text=f"Đã đổi {len(idx)} lệnh ảnh / màu thành TAP"
                                    + (f", trả {restored} SLEEP về thời gian chờ thật" if restored else "")
                                    + (f", đặt {added} SLEEP = 2000ms để chờ màn hình (sửa lại nếu cần)" if added else "")
                                    + (f"; bỏ qua {skipped} IF_IMG_AT (lệnh rẽ nhánh)" if skipped else "")
                                    + " (↶ Hoàn tác nếu nhầm).")

    def swipe_to_tap(self):
        """Chạm tay bị ghi nhầm thành vuốt (ngón tay xê dịch) → đổi thành TAP tại điểm nhấc tay."""
        idx = [i for i in self._sel_actions() if self.actions[i].get("type") == "swipe"]
        if not idx:
            self.info_label.config(text="Chọn dòng SWIPE / CURVE muốn đổi thành TAP.")
            return
        for i in idx:
            a = self.actions[i]
            new = {"type": "tap", "x": a["x2"], "y": a["y2"], "note": "từ vuốt"}
            if a.get("res"):
                new["res"] = a["res"]
            self.actions[i] = new
        self._refresh_list(select=idx)
        self.info_label.config(text=f"Đã đổi {len(idx)} lệnh vuốt thành TAP (↶ Hoàn tác nếu nhầm).")

    def _show_context_menu(self, event):
        lb = self.actions_list
        idx = lb.nearest(event.y)
        if idx >= 0 and not lb.selection_includes(idx):
            lb.selection_clear(0, "end")
            lb.selection_set(idx)
            lb.activate(idx)
            self._redraw_markers()
        try:
            self.ctx_menu.tk_popup(event.x_root, event.y_root)
        finally:
            self.ctx_menu.grab_release()

    def copy_selected(self, silent=False):
        idx = self._sel_actions()
        if not idx:
            if not silent:
                messagebox.showinfo("Copy", "Hãy chọn một hoặc nhiều dòng để copy.")
            return
        self.clipboard = [copy.deepcopy(self.actions[i]) for i in idx]
        self.info_label.config(text=f"Đã copy {len(self.clipboard)} lệnh.")

    def paste_actions(self, silent=False):
        if not self.clipboard:
            if not silent:
                messagebox.showinfo("Paste", "Chưa có gì trong clipboard.")
            return
        idx = self._sel_actions()
        insert_at = max(idx) + 1 if idx else len(self.actions)
        for k, act in enumerate(self.clipboard):
            self.actions.insert(insert_at + k, copy.deepcopy(act))
        self._refresh_list(select=list(range(insert_at, insert_at + len(self.clipboard))))
        self.info_label.config(text=f"Đã paste {len(self.clipboard)} lệnh.")

    def insert_script_at(self):
        path = filedialog.askopenfilename(title="Chọn script .txt để chèn vào",
                                          filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not path:
            return
        try:
            new = parse_script_file(path)
        except Exception as e:
            messagebox.showerror("Lỗi", str(e))
            return
        if not new:
            messagebox.showinfo("Trống", "Script không có lệnh.")
            return
        idx = self._sel_actions()
        insert_at = max(idx) + 1 if idx else len(self.actions)
        for k, act in enumerate(new):
            self.actions.insert(insert_at + k, act)
        self._refresh_list(select=list(range(insert_at, insert_at + len(new))))
        self.info_label.config(text=f"Đã chèn {len(new)} lệnh từ {os.path.basename(path)} vào vị trí #{insert_at + 1}")

    def rename_selected(self):
        idx = self._sel_actions()
        if not idx:
            messagebox.showinfo("Chọn lệnh", "Hãy chọn một dòng để đặt tên.")
            return
        a = self.actions[idx[0]]
        name = simpledialog.askstring("Đặt tên lệnh", "Tên hiển thị (để trống = hiện mặc định):",
                                      initialvalue=a.get("name", ""))
        if name is None:
            return
        a["name"] = name.strip()
        self._refresh_list(select=[idx[0]])

    def edit_note(self):
        idx = self._sel_actions()
        if not idx:
            return
        a = self.actions[idx[0]]
        if a.get("type") == "note":
            return self.edit_selected()
        note = simpledialog.askstring("Ghi chú", "Ghi chú cho lệnh này:", initialvalue=a.get("note", ""))
        if note is not None:
            a["note"] = note
            self._refresh_list(select=[idx[0]])

    def _ask_nums(self, title, prompt, initial, n_min, cast=int):
        s = simpledialog.askstring(title, prompt, initialvalue=initial)
        if s is None:
            return None
        try:
            vals = [cast(v) for v in s.replace(",", " ").split()]
        except ValueError:
            messagebox.showerror("Sai định dạng", "Hãy nhập số, cách nhau bởi dấu cách.")
            return None
        if len(vals) < n_min:
            messagebox.showerror("Thiếu giá trị", f"Cần ít nhất {n_min} số.")
            return None
        return vals

    def edit_selected(self):
        idx = self._sel_actions()
        if not idx:
            messagebox.showinfo("Chọn lệnh", "Hãy chọn một dòng để sửa.")
            return
        i = idx[0]
        a = self.actions[i]
        t = a.get("type")
        A = simpledialog

        if t == "tap":
            v = self._ask_nums("Sửa TAP", "X Y:", f"{a['x']} {a['y']}", 2)
            if not v:
                return
            a["x"], a["y"] = v[0], v[1]
        elif t == "swipe":
            v = self._ask_nums("Sửa SWIPE", "x1 y1 x2 y2 thời_gian_ms:",
                               f"{a['x1']} {a['y1']} {a['x2']} {a['y2']} {a.get('dur', 400)}", 5)
            if not v:
                return
            a.update(x1=v[0], y1=v[1], x2=v[2], y2=v[3], dur=v[4])
            a["curve"] = messagebox.askyesno("SWIPE", "Dùng SWIPE_CURVE (vuốt cong giống người)?")
        elif t == "long_press":
            v = self._ask_nums("Sửa NHẤN GIỮ", "X Y thời_gian_ms:", f"{a['x']} {a['y']} {a.get('ms', 800)}", 3)
            if not v:
                return
            a.update(x=v[0], y=v[1], ms=v[2])
        elif t == "tap_random":
            init = " ".join(f"{p[0]} {p[1]}" for p in a.get("points", []))
            v = self._ask_nums("Sửa TAP_RANDOM", "Các điểm: x1 y1 x2 y2 ...", init, 2)
            if not v:
                return
            a["points"] = [[v[k], v[k + 1]] for k in range(0, len(v) - 1, 2)]
        elif t == "sleep":
            ms = A.askinteger("Sửa SLEEP", "ms:", initialvalue=a.get("ms", 1000), minvalue=1)
            if ms is None:
                return
            a["ms"] = ms
        elif t == "wait_r":
            v = self._ask_nums("Sửa WAIT", "Min Max (giây):", f"{a.get('min', 1.0)} {a.get('max', 2.0)}", 2, float)
            if not v:
                return
            a["min"], a["max"] = min(v[0], v[1]), max(v[0], v[1])
        elif t == "key":
            key = A.askstring("Sửa KEY", "Key:", initialvalue=a.get("key", "BACK"))
            if not key:
                return
            a["key"] = key.strip().upper()
        elif t == "text":
            txt = A.askstring("Sửa TEXT", "Nội dung:", initialvalue=a.get("text", ""))
            if txt is None:
                return
            a["text"] = txt
        elif t == "notify_after":
            tm = A.askstring("Sửa hẹn giờ", "Sau bao lâu? (30:20 hoặc giây):", initialvalue=a.get("time", ""))
            if tm is None:
                return
            msg = A.askstring("Sửa hẹn giờ", "Nội dung:", initialvalue=a.get("msg", ""))
            if msg is None:
                return
            a["time"], a["msg"] = tm.strip(), msg.strip()
        elif t in AT_TYPES:
            extra = " chờ_giây" if t == "wait_tap_if" else ""
            init = f"{a['x']} {a['y']} {a.get('radius', 60)} {a.get('min_score', 0.75)}"
            if t == "wait_tap_if":
                init += f" {float(a.get('timeout', 10)):g}"
            v = self._ask_nums(f"Sửa {t.upper()}", f"X Y bán_kính(px) độ_giống(0.5–0.95){extra}:", init, 4, float)
            if not v:
                return
            a["x"], a["y"], a["radius"] = int(v[0]), int(v[1]), max(5, int(v[2]))
            a["min_score"] = round(max(0.3, min(0.99, v[3])), 3)
            if t == "wait_tap_if" and len(v) >= 5:
                a["timeout"] = max(0.0, v[4])
        elif t in IMAGE_TYPES:
            sc = A.askfloat("Sửa score", "Min score (0.4–0.95):", initialvalue=a.get("min_score", 0.65))
            if sc is None:
                return
            a["min_score"] = round(max(0.3, min(0.99, sc)), 3)
            if t == "wait_tap":
                to = A.askinteger("Sửa WAIT_TAP", "Đợi tối đa (giây, 0 = vô hạn):",
                                  initialvalue=a.get("timeout", 0), minvalue=0)
                if to is not None:
                    a["timeout"] = to
        elif t == "wait_still":
            s_ = A.askstring("Sửa WAIT_STILL", "X Y bán_kính(0 = cả màn hình) giây_tối_đa ngưỡng_%:",
                             initialvalue=f"{a.get('x', 0)} {a.get('y', 0)} {a.get('radius', 0)} "
                                          f"{float(a.get('timeout', 5)):g} {float(a.get('thr', 0.1)):g}")
            if s_ is None:
                return
            try:
                v = [float(q) for q in s_.split()]
                a.update(x=int(v[0]), y=int(v[1]), radius=int(v[2]), timeout=v[3] if len(v) > 3 else 5.0,
                         thr=v[4] if len(v) > 4 else 0.1)
            except Exception:
                messagebox.showerror("Sai định dạng", "Ví dụ: 540 1100 150 5 0.1")
                return
        elif t == "tap_motion":
            s_ = A.askstring("Sửa TAP_MOTION", "X Y bán_kính giây đón_đầu_ms diện_tích:",
                             initialvalue=f"{a['x']} {a['y']} {a.get('radius', 200)} {float(a.get('timeout', 5)):g} "
                                          f"{a.get('lead', 0)} {a.get('area', 150)}")
            if s_ is None:
                return
            try:
                v = [float(q) for q in s_.split()]
                a.update(x=int(v[0]), y=int(v[1]), radius=int(v[2]), timeout=v[3], lead=int(v[4]), area=int(v[5]))
            except Exception:
                messagebox.showerror("Sai định dạng", "Ví dụ: 540 1100 200 5 200 150")
                return
            a["fallback"] = messagebox.askyesno("TAP_MOTION", "Không thấy gì chuyển động → vẫn bấm toạ độ?",
                                                default="yes" if a.get("fallback") else "no")
        elif t == "tap_color":
            s = A.askstring("Sửa MÀU → bấm", "X Y MÀU(RRGGBB) sai_số chờ_giây(0 = 1 lần):",
                            initialvalue=f"{a['x']} {a['y']} {a.get('color', '')} {a.get('tol', 30)} "
                                         f"{float(a.get('timeout', 0) or 0):g}")
            if s is None:
                return
            try:
                p = s.split()
                int(p[2].lstrip("#"), 16)
                a.update(x=int(p[0]), y=int(p[1]), color=p[2].lstrip("#").upper()[:6], tol=int(p[3]),
                         timeout=float(p[4]) if len(p) >= 5 else 0.0)
            except Exception:
                messagebox.showerror("Sai định dạng", "Ví dụ: 540 1200 FF3300 30 10")
                return
            a["fallback"] = messagebox.askyesno("MÀU → bấm", "Sai màu / hết giờ → vẫn bấm theo toạ độ?",
                                                default="yes" if a.get("fallback") else "no")
        elif t == "pixel_if":
            s = A.askstring("Sửa PIXEL_IF", "X Y MÀU(RRGGBB) độ_lệch:",
                            initialvalue=f"{a['x']} {a['y']} {a.get('color', '')} {a.get('tol', 20)}")
            if s is None:
                return
            try:
                p = s.split()
                int(p[2].lstrip("#"), 16)
                a.update(x=int(p[0]), y=int(p[1]), color=p[2].lstrip("#").upper()[:6], tol=int(p[3]))
            except Exception:
                messagebox.showerror("Sai định dạng", "Ví dụ: 540 1200 FF3300 20")
                return
        elif t in ("tap_colors", "if_colors") or (t == "screen_def" and a.get("points")):
            self._colors_dialog("screen" if t == "screen_def" else "colors", index=i)
            return
        elif t == "screen_def":
            s_ = A.askstring("Sửa dấu hiệu màn hình (ảnh)", "Tên  bán_kính(px)  độ_giống(0.5–0.95):",
                             initialvalue=f"{screen_name(a.get('name'))} {a.get('radius', 60)} {a.get('min_score', 0.8)}")
            if not s_:
                return
            try:
                p_ = s_.split()
                a.update(name=screen_name(p_[0]), radius=max(5, int(float(p_[1]))),
                         min_score=round(max(0.3, min(0.99, float(p_[2]))), 3))
            except (ValueError, IndexError):
                messagebox.showerror("Sai định dạng", "Ví dụ: sanh 60 0.8")
                return
        elif t == "wait_screen":
            self.add_wait_screen(index=i)
            return
        elif t == "screen_switch":
            self.add_screen_switch(index=i)
            return
        elif t == "app":
            self.add_app_cmd(index=i)
            return
        elif t == "pinch":
            self.add_pinch(index=i)
            return
        elif t == "on_fail":
            self.add_on_fail(index=i)
            return
        elif t == "state_max":
            self.add_state_max(index=i)
            return
        elif t == "state_watch":
            v = simpledialog.askfloat("⏰ STATE_WATCH", "Tự dò màn hình mỗi bao nhiêu giây? (2–5 là hợp lý)",
                                      initialvalue=float(a.get("sec", 3)), minvalue=1, maxvalue=600, parent=self)
            if v is None:
                return
            a["sec"] = v
        elif t == "loop":
            n = A.askinteger("Sửa LOOP", "Số lần lặp:", initialvalue=a.get("count", 1), minvalue=1)
            if n is None:
                return
            a["count"] = n
        elif t == "label":
            name = A.askstring("Sửa LABEL", "Tên nhãn:", initialvalue=a.get("label", ""))
            if not name:
                return
            a["label"] = safe_name(name)
        elif t == "goto":
            s = A.askstring("Sửa GOTO", "Nhãn  số_lần (0 = vô hạn):", initialvalue=f"{a.get('label', '')} {a.get('count', 1)}")
            if not s:
                return
            p = s.split()
            a["label"] = p[0]
            if len(p) > 1 and p[1].isdigit():
                a["count"] = int(p[1])
        elif t == "note":
            txt = A.askstring("Sửa ghi chú", "Nội dung:", initialvalue=a.get("text", ""))
            if txt is None:
                return
            a["text"] = txt
        elif t == "raw":
            line = A.askstring("Sửa dòng lệnh", "Dòng lệnh toolclick:", initialvalue=a.get("line", ""))
            if not line:
                return
            new = parse_line(line.strip())
            if new:
                self.actions[i] = new
        elif t == "end_loop":
            return
        else:
            messagebox.showinfo("Không hỗ trợ", f"Loại lệnh '{t}' chưa có form sửa nhanh.\nBạn có thể xóa và thêm lại.")
            return
        self._refresh_list(select=[i])
        self.info_label.config(text=f"Đã sửa lệnh #{i + 1}")

    def delete_selected(self):
        idx = self._sel_actions()
        if not idx:
            return
        for i in sorted(idx, reverse=True):
            del self.actions[i]
        nxt = min(min(idx), len(self.actions) - 1)
        self._refresh_list(select=[nxt] if nxt >= 0 else None)
        self.info_label.config(text=f"Đã xóa {len(idx)} lệnh (Ctrl+Z để hoàn tác).")

    def clear_all(self):
        if self.actions and messagebox.askyesno("Xóa tất cả", "Xóa toàn bộ danh sách lệnh?\n(Có thể Ctrl+Z để lấy lại)"):
            self.actions.clear()
            self._refresh_list()

    def move_item(self, direction):
        if self._filtering():
            self.info_label.config(text="Tắt bộ lọc tìm kiếm trước khi di chuyển lệnh.")
            return
        idx = self._sel_actions()
        if not idx:
            return
        i = idx[0]
        j = i + direction
        if 0 <= j < len(self.actions):
            self.actions[i], self.actions[j] = self.actions[j], self.actions[i]
            self._refresh_list(select=[j])

    # ------------------------------------------------------------------
    # Độ phân giải
    # ------------------------------------------------------------------
    def sync_devices_ui(self):
        """🔧 Đồng bộ máy: bảng so mọi máy với máy mẫu + đặt giống + đo lệch giao diện game."""
        devs = list(getattr(self, "_devs", []) or [])
        if not devs:
            messagebox.showinfo("🔧 Đồng bộ máy", "Chưa thấy máy nào.")
            return
        nums = device_numbers(devs)
        lab = {s: f"#{nums.get(s, '?')} " + (get_nickname(s) or s) for s in devs}
        win = tk.Toplevel(self)
        win.title("🔧 Đồng bộ màn hình các máy")
        win.geometry("1180x560")
        top = ttk.Frame(win)
        top.pack(fill="x", padx=8, pady=6)
        ttk.Label(top, text="Máy mẫu (máy bạn ghi script):").pack(side="left")
        ref_var = tk.StringVar(value=lab.get(self.serial, lab[devs[0]]))
        ttk.Combobox(top, textvariable=ref_var, values=[lab[s] for s in devs], state="readonly", width=24).pack(side="left", padx=4)
        status = tk.StringVar(value="Đang đọc cài đặt các máy...")
        ttk.Label(top, textvariable=status, foreground="#555").pack(side="left", padx=10)
        cols = (("may", "Máy", 150), ("res", "Độ phân giải", 135), ("dpi", "DPI", 50), ("font", "Cỡ chữ", 60),
                ("nav", "Điều hướng", 120), ("anim", "Hiệu ứng", 90), ("lech", "Lệch giao diện", 150),
                ("kl", "Kết luận", 380))
        tree = ttk.Treeview(win, columns=[c[0] for c in cols], show="headings", selectmode="extended")
        for c, t, w in cols:
            tree.heading(c, text=t)
            tree.column(c, width=w, anchor="w" if c in ("may", "kl", "nav") else "center")
        tree.tag_configure("bad", background="#f8d0d0", foreground="#a01818")
        tree.tag_configure("ok", foreground="#1e7e34")
        tree.tag_configure("ref", background="#dbe9ff")
        tree.pack(fill="both", expand=True, padx=8)
        ttk.Label(win, foreground="#555", justify="left", text=(
            "Xanh dương = máy mẫu · Đỏ = khác máy mẫu → script ghi trên máy mẫu chạy trên máy này sẽ lệch.\n"
            "Lệch giao diện: để TẤT CẢ máy cùng 1 màn hình game (vd sảnh) rồi bấm 📸 — đo được cả lệch do thanh điều hướng, "
            "toàn màn hình của game, game tự co giãn... (những thứ cài đặt không cho thấy)."), wraplength=1140).pack(anchor="w", padx=8, pady=4)
        bf = ttk.Frame(win)
        bf.pack(fill="x", padx=8, pady=6)
        data, shots, offs = {}, {}, {}
        busy = {"n": 0, "done": []}     # luồng ngầm chỉ ghi dữ liệu; vẽ lại do vòng poll ở luồng giao diện

        def poll():
            if not win.winfo_exists():
                return
            busy["dirty"] = False
            while busy["done"]:
                busy["done"].pop(0)()
            redraw()
            if busy["n"] > 0 or busy.get("dirty"):
                win.after(250, poll)
            else:
                busy["polling"] = False

        def bg(fn):
            busy["n"] += 1

            def run():
                try:
                    fn()
                finally:
                    busy["n"] -= 1
                    busy["dirty"] = True
            threading.Thread(target=run, daemon=True).start()
            if not busy.get("polling"):
                busy["polling"] = True
                win.after(250, poll)

        def ref():
            return next((s for s in devs if lab[s] == ref_var.get()), devs[0])

        def nav_txt(d):
            k = d.get("keys", {})
            g = k.get("global/navigation_bar_gesture_while_hidden", "")
            m = k.get("secure/navigation_mode", "")
            if g:
                return "cử chỉ" if g == "1" else "3 nút"
            if m:
                return {"0": "3 nút", "1": "2 nút", "2": "cử chỉ"}.get(m, m)
            return "?"

        def redraw():
            r = ref()
            rd = data.get(r)
            for s in devs:
                d = data.get(s)
                if d is None:
                    vals = (lab[s], "…", "", "", "", "", "", "đang đọc...")
                    tag = ""
                elif not d.get("ok"):
                    vals = (lab[s], "?", "", "", "", "", "", "❌ không đọc được (máy mất kết nối?)")
                    tag = "bad"
                else:
                    k = d["keys"]
                    anim = "/".join((k.get(f"global/{n}_scale", "") or "1") for n in ("window_animation", "transition_animation", "animator_duration"))
                    o = offs.get(s)
                    if s == r:
                        lech = "(mẫu)" if s in shots else ""
                    elif o is None:
                        lech = ""
                    elif o == "khac":
                        lech = "❓ khác màn hình"
                    else:
                        parts = []
                        for nm, v in (("trên", o["top"]), ("dưới", o["bot"])):
                            if v is not None:
                                parts.append(f"{nm} {v:+d}")
                        lech = ("✅ " if all(v is None or abs(v) <= 8 for v in (o["top"], o["bot"])) and abs(o["dx"]) <= 8
                                else "⚠ ") + " ".join(parts) + (f" ngang {o['dx']:+d}" if abs(o["dx"]) > 8 else "") + " px"
                    if s == r:
                        kl, tag = "MÁY MẪU", "ref"
                    else:
                        dif = display_diffs(rd, d) if rd else []
                        if dif:
                            kl = "❌ " + "; ".join(f"{n}: {b} (mẫu {a})" for n, a, b in dif)
                            tag = "bad"
                        elif lech.startswith("⚠"):
                            kl, tag = "❌ cài đặt giống nhưng giao diện game bị dời → xem thanh điều hướng / toàn màn hình của game", "bad"
                        else:
                            kl, tag = "✅ giống máy mẫu", "ok"
                    vals = (lab[s], d["size_eff"] + (" (đã đổi)" if d["size"] else ""), d["dpi_eff"],
                            k.get("system/font_scale", "") or "1.0", nav_txt(d), anim, lech, kl)
                if tree.exists(s):
                    tree.item(s, values=vals, tags=(tag,))
                else:
                    tree.insert("", "end", iid=s, values=vals, tags=(tag,))
            bad = [s for s in devs if "bad" in tree.item(s, "tags")]
            status.set(f"{len(bad)} máy khác máy mẫu" if bad else "✅ Tất cả máy giống máy mẫu")

        def scan(only=None):
            todo = only or devs
            for s in todo:
                data.pop(s, None)
                offs.pop(s, None)        # đã đổi cài đặt → số đo lệch cũ không còn đúng, đo lại
            redraw()
            status.set("Đang đọc cài đặt các máy...")

            def work():
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=8) as ex:
                    for s, d in zip(todo, ex.map(scan_display, todo)):
                        data[s] = d
            bg(work)

        def measure():
            if not CV2_AVAILABLE:
                messagebox.showwarning("📸", "Cần OpenCV (pip install opencv-python numpy).", parent=win)
                return
            status.set("📸 Đang chụp màn hình tất cả máy (để mọi máy cùng 1 màn hình game)...")
            offs.clear()
            shots.clear()
            r = ref()

            def work():
                from concurrent.futures import ThreadPoolExecutor
                with ThreadPoolExecutor(max_workers=6) as ex:
                    for s, im in zip(devs, ex.map(lambda x: grab_screen(x, fast=True), devs)):
                        if im is not None:
                            shots[s] = im
                for s in devs:
                    if s != r and s in shots and r in shots:
                        o = layout_offset(shots[r], shots[s])
                        offs[s] = o if o else "khac"
            bg(work)

        def apply():
            r = ref()
            rd = data.get(r)
            if not rd or not rd.get("ok"):
                messagebox.showwarning("Đồng bộ", "Chưa đọc được máy mẫu.", parent=win)
                return
            pick = [s for s in tree.selection() if s != r] or [s for s in devs if s != r and data.get(s) and display_diffs(rd, data[s])]
            pick = [s for s in pick if data.get(s) and display_diffs(rd, data[s])]
            if not pick:
                messagebox.showinfo("Đồng bộ", "Không có máy nào khác cài đặt máy mẫu.", parent=win)
                return
            lines = [f"{lab[s]}: " + ", ".join(f"{n} {b}→{a}" for n, a, b in display_diffs(rd, data[s])) for s in pick[:12]]
            if not messagebox.askyesno("✅ Đồng bộ theo máy mẫu", f"Đặt {len(pick)} máy giống {lab[r]}:\n\n" + "\n".join(lines)
                                       + ("\n..." if len(pick) > 12 else "")
                                       + "\n\nGame đang mở nên TẮT và MỞ LẠI sau khi đổi. Làm luôn?", parent=win):
                return
            status.set("Đang đặt cài đặt...")

            def work():
                log = []
                for s in pick:
                    log.append(f"{lab[s]}: " + ", ".join(apply_display(s, rd, data[s])))
                print("[ĐỒNG BỘ]\n" + "\n".join(log))
                busy["done"].append(lambda: (scan(pick), self.info_label.config(
                    text=f"🔧 Đã đồng bộ {len(pick)} máy theo {lab[r]}. "
                         "Tắt / mở lại game rồi bấm 📸 Đo lệch giao diện để chắc chắn.")))
            bg(work)

        ttk.Button(bf, text="🔍 Quét lại", command=lambda: scan()).pack(side="left", padx=3)
        ttk.Button(bf, text="📸 Đo lệch giao diện game", command=measure).pack(side="left", padx=3)
        ttk.Button(bf, text="✅ Đồng bộ theo máy mẫu (máy chọn / tất cả máy đỏ)", command=apply).pack(side="left", padx=3)
        ttk.Button(bf, text="Đóng", command=win.destroy).pack(side="right", padx=3)
        ref_var.trace_add("write", lambda *a: (offs.clear(), redraw()))
        win._keep = (ref_var, status)
        scan()

    def check_resolution(self):
        """📐 So độ phân giải máy đang chọn giữa: máy thật, Coord, script xuất, ToolClick, PhoneWall."""
        serial = self.serial
        if not serial:
            messagebox.showinfo("📐 Kiểm tra độ phân giải", "Chưa chọn máy.")
            return
        win = tk.Toplevel(self)
        win.title(f"📐 Kiểm tra độ phân giải — {self.device_var.get()}")
        win.geometry("820x560")
        out = tk.Text(win, wrap="word", font=("Consolas", 10))
        out.pack(fill="both", expand=True, padx=6, pady=6)
        out.tag_configure("ok", foreground="#1e8449")
        out.tag_configure("bad", foreground="#c0392b", font=("Consolas", 10, "bold"))
        out.tag_configure("warn", foreground="#b9770e")
        out.tag_configure("h", font=("Consolas", 11, "bold"))
        bot = ttk.Frame(win)
        bot.pack(fill="x", padx=6, pady=4)

        def put(t, tag=""):
            if _alive(win):
                out.insert("end", t + "\n", tag)
                out.see("end")

        def same(a, b):                                    # cùng kích thước (không tính xoay)
            return a and b and sorted(map(int, a[:2])) == sorted(map(int, b[:2]))

        def ratio(a):
            return max(a[0], a[1]) / float(max(1, min(a[0], a[1])))

        def work():
            info = {}
            r = adb(serial, "shell", "wm", "size", timeout=8)
            wm = (r.stdout or "") + (r.stderr or "")
            mo = re.search(r"Override size:\s*(\d+)x(\d+)", wm)
            mp = re.search(r"Physical size:\s*(\d+)x(\d+)", wm)
            info["phys"] = (int(mp.group(1)), int(mp.group(2))) if mp else None
            info["real"] = (int(mo.group(1)), int(mo.group(2))) if mo else info["phys"]
            r = adb(serial, "shell", "wm", "density", timeout=8)
            dd = re.findall(r"(\d+)", (r.stdout or ""))
            info["dpi"] = dd[-1] if dd else "?"
            sh_dir = _shared_dir()

            def load(name):
                try:
                    with open(os.path.join(sh_dir, name), encoding="utf-8") as f:
                        return json.load(f)
                except Exception:
                    return None
            info["tc"] = load("toolclick_display.json")
            info["pw"] = load("phonewall_display.json")
            win.after(0, lambda: show(info))

        def show(info):
            if not _alive(win):
                return
            out.delete("1.0", "end")
            real = info["real"]
            bad = 0
            put("1) MÁY THẬT (adb wm size — chuẩn để so)", "h")
            if not real:
                put("   ❌ Không đọc được (máy mất kết nối?)", "bad")
                return
            put(f"   Đang dùng: {real[0]}x{real[1]}   DPI {info['dpi']}"
                + (f"   (gốc {info['phys'][0]}x{info['phys'][1]})" if info["phys"] and info["phys"] != real else ""))

            put("\n2) COORD (máy đang chọn)", "h")
            cw = (self.screen_w, self.screen_h)
            if same(cw, real):
                put(f"   ✅ {cw[0]}x{cw[1]} — khớp", "ok")
            else:
                bad += 1
                put(f"   ❌ Coord đang tính {cw[0]}x{cw[1]} ≠ máy {real[0]}x{real[1]} → bấm 'Refresh' rồi 'Chụp màn hình' lại", "bad")
            if self.original_img is not None:
                iw = self.original_img.size
                if not same(iw, real):
                    put(f"   ⚠ Ảnh màn hình đang hiện {iw[0]}x{iw[1]} (chụp lúc máy khác độ phân giải) → Chụp màn hình lại", "warn")
            recs = {}
            for a in self.actions:
                if a.get("type") in COORD_TYPES and a.get("res"):
                    k = f"{a['res'][0]}x{a['res'][1]}"
                    recs[k] = recs.get(k, 0) + 1
            if recs:
                diff = {k: v for k, v in recs.items() if not same([int(x) for x in k.split("x")], real)}
                txt = ", ".join(f"{k}: {v} lệnh" for k, v in recs.items())
                if diff:
                    put(f"   ⚠ Lệnh trong danh sách ghi ở: {txt} → lệnh ghi ở độ phân giải khác được quy đổi theo tỉ lệ (dễ lệch vài px)", "warn")
                else:
                    put(f"   ✅ Các lệnh đều ghi ở {txt}", "ok")

            put("\n3) SCRIPT XUẤT RA (dòng '# Screen:' ToolClick dùng để quy đổi)", "h")
            try:
                tg = self._target_res()
            except Exception:
                tg = None
            exp = tg or cw
            if same(exp, real):
                put(f"   ✅ # Screen: {exp[0]}x{exp[1]} — ToolClick không phải quy đổi trên máy này", "ok")
            else:
                put(f"   ⚠ # Screen: {exp[0]}x{exp[1]} ≠ máy {real[0]}x{real[1]} → ToolClick sẽ quy đổi theo tỉ lệ"
                    + (" (ô 'Xuất theo độ phân giải' đang đặt)" if tg else ""), "warn")
                if abs(ratio(exp) - ratio(real)) > 0.01:
                    bad += 1
                    put("   ❌ Khác cả TỈ LỆ khung hình → quy đổi sẽ méo, bấm lệch theo chiều dọc/ngang", "bad")

            put("\n4) TOOLCLICK", "h")
            tc = (info["tc"] or {}).get("devices", {}).get(serial)
            if not tc:
                put("   – Chưa có số liệu (ToolClick chưa mở / chưa chạy máy này, hoặc bản ToolClick cũ)", "warn")
            else:
                age = int(time.time() - float(tc[2])) if len(tc) > 2 else -1
                agetxt = f" (đọc {age // 60} phút {age % 60} giây trước)" if age >= 0 else ""
                if same(tc, real):
                    put(f"   ✅ {tc[0]}x{tc[1]} — khớp{agetxt}", "ok")
                else:
                    bad += 1
                    put(f"   ❌ ToolClick đang hiểu {tc[0]}x{tc[1]} ≠ máy {real[0]}x{real[1]}{agetxt} → "
                        "dừng script của máy này rồi chạy lại (ToolClick đọc lại độ phân giải lúc bắt đầu chạy)", "bad")

            put("\n5) PHONEWALL", "h")
            pw = info["pw"] or {}
            pd = (pw.get("devices") or {}).get(serial)
            age = int(time.time() - float(pw.get("updated", 0))) if pw else -1
            if not pw:
                put("   – Chưa có số liệu (PhoneWall chưa mở, hoặc bản PhoneWall cũ — cần bản mới)", "warn")
            elif not pd:
                put("   – PhoneWall đang không xem máy này", "warn")
            else:
                v = pd.get("video") or [0, 0]
                v = v if v[0] > 0 else (pd.get("frame") or [0, 0])
                if v[0] <= 0:
                    put("   – PhoneWall chưa nhận được hình của máy này", "warn")
                elif abs(ratio(v) - ratio(real)) <= 0.01:
                    note = "" if same(v, real) else " (hình thu nhỏ cho nhẹ — bình thường, toạ độ vẫn đúng tỉ lệ)"
                    put(f"   ✅ Hình {v[0]}x{v[1]} cùng tỉ lệ với máy{note}", "ok")
                else:
                    bad += 1
                    put(f"   ❌ Hình PhoneWall {v[0]}x{v[1]} KHÁC tỉ lệ máy {real[0]}x{real[1]} → ghi chạm từ PhoneWall sẽ lệch. "
                        "Tắt/mở lại ô máy này trên PhoneWall (máy vừa đổi độ phân giải)", "bad")
                if age > 120:
                    put(f"   ⚠ Số liệu cũ {age // 60} phút — PhoneWall có đang mở không?", "warn")
            ad = (pw.get("auto_display") or "").split(",")
            if len(ad) >= 3 and ad[0].isdigit():
                want = (int(ad[0]), int(ad[1]))
                if same(want, real) and str(ad[2]) == str(info["dpi"]):
                    put(f"   ✅ 'Luôn tự đặt độ phân giải' = {want[0]}x{want[1]} DPI {ad[2]} — máy đúng như vậy", "ok")
                else:
                    bad += 1
                    put(f"   ❌ PhoneWall đặt mặc định {want[0]}x{want[1]} DPI {ad[2]} nhưng máy đang {real[0]}x{real[1]} DPI {info['dpi']} "
                        "→ máy chưa được đặt lại / bị đổi tay. Mở PhoneWall: 📐 Đồng bộ độ phân giải", "bad")

            put("\n===== KẾT LUẬN =====", "h")
            if bad:
                put(f"❌ Có {bad} chỗ KHÔNG khớp — sửa theo hướng dẫn màu đỏ ở trên rồi bấm 🔄 Kiểm tra lại.", "bad")
            else:
                put("✅ Độ phân giải khớp giữa máy, Coord, script, ToolClick và PhoneWall. "
                    "Nếu vẫn bấm lệch: dùng ToolClick '🎯 Đo độ lệch bấm', hoặc màn hình game lúc chạy khác lúc ghi.", "ok")

        def again():
            out.delete("1.0", "end")
            put("Đang đọc...")
            threading.Thread(target=work, daemon=True).start()
        ttk.Button(bot, text="🔄 Kiểm tra lại", command=again).pack(side="left")
        again()

    def _fill_target_res(self):
        self.target_res_var.set(f"{self.screen_w}x{self.screen_h}")

    def _target_res(self):
        s = self.target_res_var.get().strip()
        if not s:
            return None
        m = re.match(r"^\s*(\d+)\s*[xX×* ,]\s*(\d+)\s*$", s)
        if not m:
            raise ValueError("Độ phân giải phải dạng 720x1600")
        return int(m.group(1)), int(m.group(2))

    def convert_to_current_res(self):
        cur = [self.screen_w, self.screen_h]
        n = 0
        for a in self.actions:
            t = a.get("type")
            res = a.get("res")
            if t not in COORD_TYPES or not res or list(res) == cur:
                continue
            if t in AT_TYPES:
                a.setdefault("tpl_res", list(res))      # ảnh mẫu vẫn ở độ phân giải lúc cắt
                a["radius"] = max(5, int(round(float(a.get("radius", 60)) * cur[0] / float(res[0]))))
            if t in ("tap", "long_press", "pixel_if", "tap_color", "wait_still", "tap_motion") + AT_TYPES:
                a["x"], a["y"] = scale_xy(res, cur, a["x"], a["y"])
            elif t == "swipe":
                a["x1"], a["y1"] = scale_xy(res, cur, a["x1"], a["y1"])
                a["x2"], a["y2"] = scale_xy(res, cur, a["x2"], a["y2"])
            elif t == "tap_random":
                a["points"] = [list(scale_xy(res, cur, p[0], p[1])) for p in a.get("points", [])]
            if t in ("tap_colors", "if_colors", "screen_def", "pinch"):
                if a.get("points"):
                    a["points"] = [list(scale_xy(res, cur, p[0], p[1])) + [p[2]] for p in a["points"]]
                if "x" in a:
                    a["x"], a["y"] = scale_xy(res, cur, a["x"], a["y"])
                k_ = cur[0] / float(res[0])
                if t == "pinch":
                    a["d1"], a["d2"] = int(round(a.get("d1", 200) * k_)), int(round(a.get("d2", 600) * k_))
                if t == "screen_def" and a.get("path"):
                    a.setdefault("tpl_res", list(res))
                    a["radius"] = max(5, int(round(float(a.get("radius", 60)) * k_)))
            a["res"] = list(cur)
            n += 1
        self._refresh_list()
        self.info_label.config(text=f"Đã đổi {n} lệnh sang {cur[0]}x{cur[1]}.")

    # ------------------------------------------------------------------
    # Xuất / mở file
    # ------------------------------------------------------------------
    def auto_name_script(self):
        ts = time.strftime("%m%d_%H%M")
        tags = []
        names = {"find_tap": "find", "tap_random": "randtap", "if_img": "if", "swipe": "swipe",
                 "watch_tap": "watch", "tap": "tap", "long_press": "hold", "pixel_if": "pixel", "loop": "loop"}
        for a in self.actions[:8]:
            tag = names.get(a.get("type"))
            if tag and tag not in tags:
                tags.append(tag)
        name = f"{'_'.join(tags[:3]) if tags else 'script'}_{ts}"
        self.script_name_var.set(name)
        self.info_label.config(text=f"Tên gợi ý: {name}")

    def _build_export(self, out_dir):
        ctx = {
            "out_dir": out_dir,
            "target": self._target_res(),
            "screen": (self.screen_w, self.screen_h),
            "serial": self.serial,
            "random_tap": self.use_random_tap_var.get(),
            "touch_area": self._int(self.touch_area_var, 8),
            "unroll": not self.native_loop_var.get(),
            "native_long": self.native_long_var.get(),
            "meta": self.meta_var.get(),
            "warnings": [],
            "needs": set(),
        }
        lines = build_export_lines(self.actions, ctx)
        warns = list(dict.fromkeys(ctx["warnings"]))
        if ctx["needs"]:
            warns.insert(0, "Các lệnh sau cần toolclick hỗ trợ: " + ", ".join(sorted(ctx["needs"])))
        return lines, warns

    def _schedule_auto_sync(self):
        """Sửa xong 1.5 giây → ghi lại file .txt đã xuất cho toolclick (không hỏi, không bật hộp thoại)."""
        if not getattr(self, "auto_sync_var", None) or not self.auto_sync_var.get():
            return
        if not self.current_file or not str(self.current_file).lower().endswith(".txt"):
            return
        if getattr(self, "_sync_job", None):
            try:
                self.after_cancel(self._sync_job)
            except Exception:
                pass
        self._sync_job = self.after(1500, self._auto_sync)

    def _auto_sync(self):
        self._sync_job = None
        path = self.current_file
        if not path or not self.actions or not os.path.isdir(os.path.dirname(path)):
            return
        try:
            lines, _warns = self._build_export(os.path.dirname(path))
            data = "\n".join(lines) + "\n"
            try:
                with open(path, "r", encoding="utf-8") as f:
                    if f.read() == data:
                        return
            except Exception:
                pass
            with open(path, "w", encoding="utf-8") as f:
                f.write(data)
            self.info_label.config(text=f"🔄 Đã cập nhật {os.path.basename(path)} cho toolclick "
                                        f"({time.strftime('%H:%M:%S')}, {len(self.actions)} lệnh)")
        except Exception as e:
            self.info_label.config(text=f"⚠ Không tự cập nhật được {os.path.basename(path)}: {e}")

    def _write_export(self, path):
        try:
            lines, warns = self._build_export(os.path.dirname(path))
        except ValueError as e:
            messagebox.showerror("Lỗi", str(e))
            return False
        try:
            with open(path, "w", encoding="utf-8") as f:
                f.write("\n".join(lines) + "\n")
        except Exception as e:
            messagebox.showerror("Lỗi", str(e))
            return False
        self.current_file = path
        self._add_recent(path)
        msg = f"Đã xuất:\n{path}\n\n{len(self.actions)} lệnh"
        if warns:
            msg += "\n\n⚠ Lưu ý:\n- " + "\n- ".join(warns[:8])
        messagebox.showinfo("Thành công", msg)
        return True

    @staticmethod
    def _toolclick_scripts_dir():
        """Thư mục script toolclick đang dùng (toolclick ghi vào toolclick_shared/scripts_dir.txt)."""
        try:
            with open(os.path.join(_shared_dir(), "scripts_dir.txt"), "r", encoding="utf-8") as f:
                d = f.read().strip()
            return d if os.path.isdir(d) else None
        except Exception:
            return None

    def _default_dir(self):
        if self.current_file and os.path.isdir(os.path.dirname(self.current_file)):
            return os.path.dirname(self.current_file)
        if self._toolclick_scripts_dir():
            return self._toolclick_scripts_dir()
        d = os.path.join(os.path.expanduser("~"), "Desktop")
        return d if os.path.isdir(d) else os.path.expanduser("~")

    def _default_filename(self, ext):
        return (self.script_name_var.get().strip() or f"script_{time.strftime('%H%M%S')}") + ext

    def quick_export(self):
        if not self.actions:
            messagebox.showinfo("Trống", "Chưa có lệnh nào.")
            return
        # xuất thẳng vào thư mục script của toolclick (toolclick thấy ngay sau Reload); chưa biết thì ra Desktop
        desktop = self._toolclick_scripts_dir() or os.path.join(os.path.expanduser("~"), "Desktop")
        if not os.path.isdir(desktop):
            desktop = os.path.expanduser("~")
        if self._write_export(os.path.join(desktop, self._default_filename(".txt"))) and os.name == "nt":
            try:
                os.startfile(desktop)
            except Exception:
                pass

    def export_txt(self):
        if not self.actions:
            messagebox.showinfo("Trống", "Chưa có lệnh nào.")
            return
        path = filedialog.asksaveasfilename(title="Xuất file .txt cho toolclick", defaultextension=".txt",
                                            initialdir=self._default_dir(), initialfile=self._default_filename(".txt"),
                                            filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if path:
            self._write_export(path)

    def save_json(self):
        if not self.actions:
            messagebox.showinfo("Trống", "Chưa có lệnh nào.")
            return
        path = filedialog.asksaveasfilename(title="Lưu kịch bản JSON", defaultextension=".json",
                                            initialdir=self._default_dir(), initialfile=self._default_filename(".json"),
                                            filetypes=[("JSON", "*.json")])
        if not path:
            return
        data = {"version": 2, "screen": [self.screen_w, self.screen_h], "device": self.serial,
                "script_name": self.script_name_var.get(), "actions": self.actions}
        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, indent=2, ensure_ascii=False)
        except Exception as e:
            messagebox.showerror("Lỗi", str(e))
            return
        self._add_recent(path)
        self.info_label.config(text=f"Đã lưu JSON: {path}")

    def load_json(self, path=None):
        if not path:
            path = filedialog.askopenfilename(initialdir=self._default_dir(), filetypes=[("JSON", "*.json")])
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            acts = data.get("actions", []) if isinstance(data, dict) else data
            acts = [a for a in acts if isinstance(a, dict) and "type" in a]
            res = data.get("screen") if isinstance(data, dict) else None
            for a in acts:
                if res and a["type"] in COORD_TYPES and "res" not in a:
                    a["res"] = list(res)
                resolve_paths(a, os.path.dirname(path))
        except Exception as e:
            messagebox.showerror("Lỗi", str(e))
            return
        self.actions = acts
        self.script_name_var.set(os.path.splitext(os.path.basename(path))[0])
        self._add_recent(path)
        self._refresh_list()
        self.info_label.config(text=f"Đã mở {os.path.basename(path)} ({len(acts)} lệnh)")

    def open_txt_edit(self, path=None):
        if not path:
            path = filedialog.askopenfilename(title="Chọn file script .txt để chỉnh", initialdir=self._default_dir(),
                                              filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not path:
            return
        try:
            acts = parse_script_file(path)
        except Exception as e:
            messagebox.showerror("Lỗi", f"Không đọc được file:\n{e}")
            return
        if not acts:
            messagebox.showinfo("Trống", "File không có lệnh hợp lệ.")
            return
        self.actions = acts
        self.current_file = path
        self.script_name_var.set(os.path.splitext(os.path.basename(path))[0])
        self._add_recent(path)
        self._refresh_list()
        raw = sum(1 for a in acts if a.get("type") == "raw")
        extra = f" — {raw} dòng không nhận dạng (màu đỏ, vẫn giữ nguyên khi xuất)" if raw else ""
        self.info_label.config(text=f"Đã mở: {os.path.basename(path)} ({len(acts)} lệnh){extra}")

    def open_old_to_copy(self):
        path = filedialog.askopenfilename(title="Chọn script cũ để copy lệnh", initialdir=self._default_dir(),
                                          filetypes=[("Text", "*.txt"), ("All", "*.*")])
        if not path:
            return
        try:
            old = parse_script_file(path)
        except Exception as e:
            messagebox.showerror("Lỗi", str(e))
            return
        if not old:
            messagebox.showinfo("Trống", "Script cũ không có lệnh.")
            return

        win = tk.Toplevel(self)
        win.title(f"Copy từ: {os.path.basename(path)}")
        win.geometry("560x440")
        win.transient(self)
        win.grab_set()
        ttk.Label(win, text="Chọn lệnh muốn copy sang script hiện tại (Ctrl/Shift để chọn nhiều):").pack(
            anchor="w", padx=8, pady=4)
        lb = tk.Listbox(win, selectmode="extended", font=("Consolas", 10))
        lb.pack(fill="both", expand=True, padx=8, pady=4)
        for i, a in enumerate(old):
            lb.insert("end", self._action_text(i, a))

        def add(items):
            start = len(self.actions)
            self.actions.extend(copy.deepcopy(items))
            self._refresh_list(select=list(range(start, len(self.actions))))
            win.destroy()
            self.info_label.config(text=f"Đã copy {len(items)} lệnh từ {os.path.basename(path)}")

        def do_copy():
            sel = list(lb.curselection())
            if not sel:
                messagebox.showinfo("Chọn lệnh", "Hãy chọn ít nhất 1 lệnh.", parent=win)
                return
            add([old[i] for i in sel])

        bf = ttk.Frame(win)
        bf.pack(fill="x", padx=8, pady=6)
        ttk.Button(bf, text="Copy mục chọn", command=do_copy).pack(side="left", padx=4)
        ttk.Button(bf, text="Copy tất cả", command=lambda: add(old)).pack(side="left", padx=4)
        ttk.Button(bf, text="Đóng", command=win.destroy).pack(side="left", padx=4)

    # ------------------------------------------------------------------
    # File gần đây
    # ------------------------------------------------------------------
    # ------------------------------------------------------------------
    # 🧹 Kiểm tra script: thiếu ảnh / điểm bấm hỏng / ảnh trùng / ảnh dư
    # ------------------------------------------------------------------
    IMG_EXT = (".png", ".jpg", ".jpeg", ".bmp")

    def current_file_is(self, path):
        cur = getattr(self, "current_file", None)
        try:
            return bool(cur) and os.path.normcase(os.path.abspath(cur)) == os.path.normcase(os.path.abspath(path))
        except Exception:
            return False

    def _script_issues(self):
        """Trả về (danh sách (mức, bước, nội dung), danh sách ảnh có thể dư)."""
        from PIL import ImageStat
        issues = []
        acts = self.actions
        used_imgs = {}
        sw, sh = self.screen_w or 0, self.screen_h or 0

        def add(level, i, msg):
            issues.append((level, i, msg))

        for i, a in enumerate(acts):
            t = a.get("type")
            # 1. file ảnh / script bị thiếu
            for k in PATH_KEYS:
                pth = a.get(k)
                if not pth or not isinstance(pth, str):
                    continue
                is_img = pth.lower().endswith(self.IMG_EXT)
                if not os.path.isfile(pth):
                    add("❌ Lỗi", i, f"Thiếu {'ảnh' if is_img else 'script'}: {os.path.basename(pth)} ({k})")
                elif is_img:
                    used_imgs.setdefault(os.path.normcase(os.path.abspath(pth)), []).append(i)
            # 2. điểm bấm hỏng / thiếu
            res = a.get("res") or [sw, sh]
            rw, rh = (res[0] or sw), (res[1] or sh)

            def out(x, y):
                try:
                    return rw and rh and not (0 <= float(x) < rw and 0 <= float(y) < rh)
                except Exception:
                    return True
            if t in ("tap", "long_press", "pixel_if", "tap_color", "wait_still", "tap_motion") + AT_TYPES:
                if a.get("x") is None or a.get("y") is None:
                    add("❌ Lỗi", i, "Thiếu toạ độ điểm bấm")
                elif out(a["x"], a["y"]):
                    add("❌ Lỗi", i, f"Điểm bấm ({a['x']},{a['y']}) nằm NGOÀI màn hình {rw}x{rh}")
            if t == "swipe":
                if out(a.get("x1", -1), a.get("y1", -1)) or out(a.get("x2", -1), a.get("y2", -1)):
                    add("❌ Lỗi", i, "Điểm vuốt nằm ngoài màn hình")
                elif abs(a.get("x1", 0) - a.get("x2", 0)) + abs(a.get("y1", 0) - a.get("y2", 0)) < 15:
                    add("⚠ Nên sửa", i, "Vuốt quá ngắn (gần như 1 cú bấm)")
            if t == "tap_random" and not a.get("points"):
                add("❌ Lỗi", i, "TAP_RANDOM không có điểm nào")
            if t == "if_img" and not a.get("then"):
                add("❌ Lỗi", i, "IF ảnh nhưng thiếu script chạy khi thấy (THEN)")
            if t == "wait_tap" and not (a.get("timeout") or 0):
                add("⚠ Nên sửa", i, "WAIT_TAP chờ vô hạn: ảnh không hiện là script đứng mãi → đặt thời gian chờ")
            if t == "tap" and str(a.get("note", "")).startswith("rec"):
                add("⚠ Nên sửa", i, "TAP mù theo toạ độ (không kèm ảnh) → lag/popup là bấm sai; nên đổi thành lệnh ảnh")
            # lệnh mới: nhiều điểm màu / màn hình / app / 2 ngón
            if t in ("tap_colors", "if_colors") or (t == "screen_def" and not a.get("path")):
                if not a.get("points"):
                    add("❌ Lỗi", i, "Chưa có điểm màu nào")
                elif len(a["points"]) == 1:
                    add("⚠ Nên sửa", i, "Chỉ 1 điểm màu → nên 3–5 điểm đặc trưng cho chắc")
                elif any(out(p[0], p[1]) for p in a["points"]):
                    add("❌ Lỗi", i, "Có điểm màu nằm NGOÀI màn hình")
            if t == "tap_colors" and out(a.get("x", -1), a.get("y", -1)):
                add("❌ Lỗi", i, "Điểm bấm nằm ngoài màn hình")
            if t == "if_colors" and not a.get("then") and not a.get("else"):
                add("❌ Lỗi", i, "IF_COLORS chưa chọn script chạy khi đúng / sai")
            if t in ("wait_screen", "screen_switch"):
                defined = {screen_name(q.get("name")) for q in acts[:i] if q.get("type") == "screen_def"}
                need = [screen_name(a.get("name"))] if t == "wait_screen" else \
                    [screen_name(k) for k, v in (a.get("map") or []) if v]
                miss = [n_ for n_ in need if n_ not in defined]
                if miss:
                    later = {screen_name(q.get("name")) for q in acts[i + 1:] if q.get("type") == "screen_def"}
                    add("❌ Lỗi" if not any(q.get("type") == "include" for q in acts[:i]) else "⚠ Nên sửa", i,
                        f"Chưa có SCREEN_DEF {', '.join(miss)} ở TRƯỚC dòng này"
                        + (" (đang nằm phía sau → kéo lên đầu script)" if set(miss) & later else ""))
            if t == "screen_switch":
                if not [v for k, v in (a.get("map") or []) if v]:
                    add("❌ Lỗi", i, "SCREEN_SWITCH chưa gán script cho màn hình nào")
                if not a.get("else"):
                    add("⚠ Nên sửa", i, "SCREEN_SWITCH không có ELSE → không nhận ra màn hình thì không tự phục hồi")
            if t == "state_max":
                nm_ = a.get("name")
                if nm_ not in ("?", "*") and nm_ not in {screen_name(q.get("name")) for q in acts if q.get("type") == "screen_def"}:
                    add("❌ Lỗi", i, f"STATE_MAX «{nm_}»: chưa có SCREEN_DEF tên này → không bao giờ nhận ra màn hình đó")
                if float(a.get("sec", 0)) < 10:
                    add("⚠ Nên sửa", i, "STATE_MAX dưới 10 giây → dễ bị phục hồi oan (máy lag, load chậm)")
                if not any(q.get("type") == "on_fail" for q in acts):
                    add("⚠ Nên sửa", i, "Có STATE_MAX mà chưa có 🛟 ON_FAIL → kẹt sẽ DỪNG máy thay vì tự phục hồi")
                if not any(q.get("type") == "state_watch" for q in acts) and \
                        not any(q.get("type") == "state_max" for q in acts[:i]):
                    add("⚠ Nên sửa", i, "Chưa có STATE_WATCH → chỉ biết màn hình khi chạy tới WAIT_SCREEN / SCREEN_SWITCH")
                if any(q.get("type") == "state_max" and q.get("name") == nm_ for q in acts[:i]):
                    add("⚠ Nên sửa", i, f"STATE_MAX «{nm_}» bị đặt 2 lần → dòng sau thắng")
            if t == "state_watch":
                if not any(q.get("type") == "state_max" for q in acts):
                    add("⚠ Nên sửa", i, "STATE_WATCH mà không có STATE_MAX nào → chỉ tốn công dò màn hình")
                if not any(q.get("type") == "screen_def" for q in acts):
                    add("❌ Lỗi", i, "STATE_WATCH cần các SCREEN_DEF để biết màn hình nào là màn hình nào")
            if t == "on_fail":
                if any(q.get("type") == "on_fail" for q in acts[:i]):
                    add("⚠ Nên sửa", i, "Có nhiều ON_FAIL → chỉ dòng đầu tiên có tác dụng")
                if a.get("fail") and self.current_file_is(a["fail"]):
                    add("❌ Lỗi", i, "ON_FAIL gọi lại chính script này → lặp vô hạn; chọn 1 script phục hồi riêng")
            if t == "wait_screen" and not a.get("fail") and not any(q.get("type") == "on_fail" for q in acts):
                add("⚠ Nên sửa", i, "WAIT_SCREEN hết giờ sẽ DỪNG script → chọn file chạy khi lỗi nếu muốn chạy tiếp")
            if t == "app" and a.get("op") != "OPEN_URL" and not PKG_RE.match(str(a.get("pkg", ""))):
                add("❌ Lỗi", i, f"'{a.get('pkg', '')}' không phải tên gói app (vd com.abc.game)")
            if t == "pinch":
                if abs(int(a.get("d1", 0)) - int(a.get("d2", 0))) < 30:
                    add("⚠ Nên sửa", i, "PINCH: 2 khoảng cách gần bằng nhau → gần như không phóng / thu")
                if out(a.get("x", -1), a.get("y", -1)):
                    add("❌ Lỗi", i, "Tâm PINCH nằm ngoài màn hình")
            for k_ in ("then", "else", "fail"):
                if t in ("tap_colors", "if_colors", "wait_screen", "screen_switch") and a.get(k_) \
                        and not os.path.isfile(a[k_]):
                    add("❌ Lỗi", i, f"Không thấy file script: {a[k_]}")
            for k_, v_ in (a.get("map") or []) if t == "screen_switch" else []:
                if v_ and not os.path.isfile(v_):
                    add("❌ Lỗi", i, f"«{k_}» → không thấy file script: {v_}")
            # 3. bấm liền nhau không chờ (máy lag dễ mất cú bấm)
            if i > 0 and t in ("tap", "long_press") + AT_TYPES[:1] and acts[i - 1].get("type") in ("tap", "long_press"):
                add("⚠ Nên sửa", i, "2 cú bấm liền nhau không có chờ → máy lag dễ mất cú bấm thứ 2")
            # 4. bước trùng y hệt bước trước
            if i > 0 and t not in ("sleep", "wait_r", "note", "end_loop") and \
                    {k: v for k, v in a.items() if k != "note"} == {k: v for k, v in acts[i - 1].items() if k != "note"}:
                add("♻ Dư", i, f"Trùng y hệt bước #{i} → có thể xoá")

        # 5. ảnh: trơn / quá to / nhiều file giống nhau
        thumbs = {}
        for pth, steps in used_imgs.items():
            try:
                im = Image.open(pth)
                w, h = im.size
                g = im.convert("L")
                if ImageStat.Stat(g).stddev[0] < 8:
                    add("⚠ Nên sửa", steps[0], f"Ảnh {os.path.basename(pth)} gần như một màu → dễ nhận nhầm, cắt lại chỗ có chữ/hình")
                if sw and sh and w * h > 0.35 * sw * sh:
                    add("⚠ Nên sửa", steps[0], f"Ảnh {os.path.basename(pth)} quá to ({w}x{h}) → chậm, dễ trượt khi màn hình đổi")
                thumbs[pth] = (w / max(1, h), list(g.resize((16, 16)).getdata()))
            except Exception:
                add("❌ Lỗi", steps[0], f"Không mở được ảnh {os.path.basename(pth)}")
        keys = list(thumbs)
        for x in range(len(keys)):
            for y in range(x + 1, len(keys)):
                (ra, da), (rb, db) = thumbs[keys[x]], thumbs[keys[y]]
                if abs(ra - rb) / max(ra, rb) < 0.15 and sum(abs(p - q) for p, q in zip(da, db)) / 256 < 6:
                    add("♻ Dư", used_imgs[keys[y]][0],
                        f"Ảnh {os.path.basename(keys[y])} giống hệt {os.path.basename(keys[x])} (bước #{used_imgs[keys[x]][0] + 1}) → dùng chung 1 file")

        # 6. ảnh trong thư mục mẫu mà KHÔNG script nào dùng (script đang mở + script gần đây + .txt cùng thư mục)
        # chỉ xét thư mục ảnh mẫu (không đụng Desktop / thư mục ảnh riêng của người dùng)
        dirs = {os.path.normcase(os.path.abspath(TEMPLATES_DIR))}
        dirs |= {os.path.dirname(p) for p in used_imgs
                 if os.path.basename(os.path.dirname(p)).lower() in ("templates", "img", "images", "anh", "toolclick_templates")}
        texts = []
        scripts = set(load_recent())
        if self.current_file:
            scripts.add(self.current_file)
        for d in list(dirs) + [os.path.dirname(x) for x in scripts if x]:
            try:
                for fn in os.listdir(d):
                    if fn.lower().endswith((".txt", ".json")):
                        scripts.add(os.path.join(d, fn))
            except Exception:
                pass
        for sp in scripts:
            try:
                with open(sp, "r", encoding="utf-8", errors="ignore") as f:
                    texts.append(f.read().lower())
            except Exception:
                pass
        blob = "\n".join(texts)
        unused = []
        for d in dirs:
            try:
                names = os.listdir(d)
            except Exception:
                continue
            for fn in names:
                full = os.path.normcase(os.path.abspath(os.path.join(d, fn)))
                if fn.lower().endswith(self.IMG_EXT) and full not in used_imgs and fn.lower() not in blob:
                    unused.append(os.path.join(d, fn))
        return issues, sorted(set(unused))

    def check_script(self):
        if not self.actions:
            messagebox.showinfo("Trống", "Chưa có lệnh nào để kiểm tra.")
            return
        issues, unused = self._script_issues()
        win = tk.Toplevel(self)
        win.title("🧹 Kiểm tra script")
        win.geometry("860x520")
        nerr = sum(1 for x in issues if x[0].startswith("❌"))
        ttk.Label(win, text=f"{len(self.actions)} bước · {nerr} lỗi · {len(issues) - nerr} gợi ý · "
                            f"{len(unused)} ảnh không script nào dùng.   Bấm đúp 1 dòng để nhảy tới bước đó.").pack(
            anchor="w", padx=8, pady=6)
        tv = ttk.Treeview(win, columns=("lv", "step", "msg"), show="headings", height=14)
        for c, txt, w in (("lv", "Mức", 90), ("step", "Bước", 60), ("msg", "Nội dung", 680)):
            tv.heading(c, text=txt)
            tv.column(c, width=w, anchor="w")
        tv.pack(fill="both", expand=True, padx=8)
        order = {"❌": 0, "⚠": 1, "♻": 2}
        for lv, i, msg in sorted(issues, key=lambda x: (order.get(x[0][0], 3), x[1])):
            tv.insert("", "end", iid=f"{len(tv.get_children())}", values=(lv, f"#{i + 1}", msg), tags=(str(i),))
        if not issues:
            tv.insert("", "end", values=("✅", "", "Không thấy lỗi nào trong các bước."))
        for f in unused[:300]:
            tv.insert("", "end", values=("♻ Ảnh dư", "", f"Không script nào dùng: {f}"))

        def jump(_e=None):
            sel = tv.selection()
            if not sel:
                return
            tags = tv.item(sel[0], "tags")
            if tags:
                self._select_actions([int(tags[0])])
        tv.bind("<Double-1>", jump)

        bf = ttk.Frame(win)
        bf.pack(fill="x", padx=8, pady=8)

        def move_unused():
            if not unused:
                return
            if not messagebox.askyesno("Chuyển ảnh dư",
                                       f"Chuyển {len(unused)} ảnh không script nào dùng vào thư mục con '_du_thua'?\n"
                                       "(Không xoá — cần thì chép lại ra.)\n\n"
                                       "Lưu ý: chỉ tìm trong script đang mở, script gần đây và các file .txt cùng thư mục. "
                                       "Script để ở chỗ khác mà dùng ảnh này thì sẽ báo thiếu ảnh.", parent=win):
                return
            moved = 0
            for f in unused:
                try:
                    dst = os.path.join(os.path.dirname(f), "_du_thua")
                    os.makedirs(dst, exist_ok=True)
                    shutil.move(f, os.path.join(dst, os.path.basename(f)))
                    moved += 1
                except Exception:
                    pass
            messagebox.showinfo("Xong", f"Đã chuyển {moved} ảnh vào '_du_thua'.", parent=win)
            win.destroy()

        ttk.Button(bf, text=f"♻ Chuyển {len(unused)} ảnh dư vào _du_thua", command=move_unused,
                   state="normal" if unused else "disabled").pack(side="left")
        ttk.Button(bf, text="🔄 Kiểm tra lại", command=lambda: (win.destroy(), self.check_script())).pack(side="left", padx=6)
        ttk.Button(bf, text="Đóng", command=win.destroy).pack(side="right")

    def _add_recent(self, path):
        p = os.path.abspath(path)
        lst = [x for x in load_recent() if os.path.normcase(x) != os.path.normcase(p)]
        lst.insert(0, p)
        save_recent(lst)
        self._rebuild_recent_menu()

    def _rebuild_recent_menu(self):
        m = self.recent_menu
        m.delete(0, "end")
        lst = load_recent()
        if not lst:
            m.add_command(label="(trống)", state="disabled")
            return
        for p in lst:
            m.add_command(label=p, command=lambda p=p: self._open_recent(p))
        m.add_separator()
        m.add_command(label="Xóa danh sách", command=self._clear_recent)

    def _open_recent(self, p):
        if not os.path.isfile(p):
            messagebox.showwarning("Không thấy file", f"File không còn tồn tại:\n{p}")
            save_recent([x for x in load_recent() if x != p])
            self._rebuild_recent_menu()
            return
        if p.lower().endswith(".json"):
            self.load_json(p)
        else:
            self.open_txt_edit(p)

    def _clear_recent(self):
        save_recent([])
        self._rebuild_recent_menu()

    # ------------------------------------------------------------------
    # Tự lưu nháp
    # ------------------------------------------------------------------
    def _autosave_soon(self):
        """Đổi dòng đang chọn → lưu sau 1 giây (tắt máy đột ngột vẫn nhớ đúng dòng)."""
        if getattr(self, "_autosave_job", None):
            self.after_cancel(self._autosave_job)
        self._autosave_job = self.after(1000, self._autosave)

    def _save_last_screen(self, force=False):
        """Lưu ảnh màn hình đang hiện (chỉ khi đổi, tối đa 10 giây/lần, chạy ngầm)."""
        img = self.original_img
        if img is None or img is getattr(self, "_last_screen_saved", None):
            return
        now = time.time()
        if not force and now - getattr(self, "_last_screen_t", 0) < 10:
            return
        self._last_screen_saved, self._last_screen_t = img, now

        def work():
            try:
                tmp = LAST_SCREEN_FILE + ".tmp.png"
                img.save(tmp, "PNG", compress_level=1)
                os.replace(tmp, LAST_SCREEN_FILE)
            except Exception as e:
                print(f"[AUTOSAVE] ảnh: {e}")
        if force:
            work()
        else:
            threading.Thread(target=work, daemon=True).start()

    def _autosave(self, force_screen=False):
        self._autosave_job = None
        try:
            if self.actions:
                self._save_last_screen(force_screen)
            sel = self._sel_actions()
            top = self.actions_list.yview()[0]
            key = json.dumps([self.actions, self.script_name_var.get(), sel, self.serial, round(top, 3)],
                             ensure_ascii=False)
            if key == self._last_autosave_key:
                return
            self._last_autosave_key = key
            if not self.actions:
                if os.path.exists(AUTOSAVE_FILE):
                    os.remove(AUTOSAVE_FILE)
                return
            data = {"saved": time.strftime("%d/%m/%Y %H:%M"), "script_name": self.script_name_var.get(),
                    "current_file": self.current_file, "actions": self.actions,
                    "selected": sel, "top": top, "serial": self.serial,
                    "screen": [self.screen_w, self.screen_h]}
            tmp = AUTOSAVE_FILE + ".tmp"
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            os.replace(tmp, AUTOSAVE_FILE)
        except Exception as e:
            print(f"[AUTOSAVE] {e}")

    def _autosave_tick(self):
        self._autosave()
        self.after(10000, self._autosave_tick)

    def _offer_restore(self):
        """Mở lại tool → tự hiện đúng script, đúng dòng đang chọn lúc tắt, kèm ảnh màn hình máy lúc đó."""
        if self.actions or not os.path.exists(AUTOSAVE_FILE):
            return
        try:
            with open(AUTOSAVE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
            acts = [a for a in data.get("actions", []) if isinstance(a, dict) and "type" in a]
        except Exception:
            return
        if not acts:
            return
        self.actions = acts
        self.script_name_var.set(data.get("script_name", ""))
        self.current_file = data.get("current_file")
        sel = [i for i in data.get("selected") or [] if isinstance(i, int) and 0 <= i < len(acts)]
        # Ảnh màn hình lần trước: hiện ngay, xem trực tiếp có hình mới thì tự thay
        shot = ""
        if self.original_img is None and os.path.exists(LAST_SCREEN_FILE):
            try:
                img = Image.open(LAST_SCREEN_FILE).convert("RGB")
                self.original_img = img
                self._last_screen_saved = img
                self.screen_w, self.screen_h = img.size
                self._display_image()
                shot = " · đang hiện ảnh màn hình lần trước"
            except Exception:
                pass
        # Chọn lại đúng máy đã dùng (nếu đang cắm)
        sv = data.get("serial")
        if sv and sv != self.serial and sv in (getattr(self, "_devs", None) or []):
            lab = next((l for l, s in self._serial_map.items() if s == sv), None)
            if lab:
                self.device_var.set(lab)
                self.on_device_select()
        self._refresh_list(select=sel or None)
        try:
            if not sel:
                self.actions_list.yview_moveto(float(data.get("top") or 0))
        except Exception:
            pass
        self._last_autosave_key = None
        where = f"dòng {sel[0] + 1}" if sel else "đầu"
        if len(sel) > 1:
            where = f"dòng {sel[0] + 1}–{sel[-1] + 1}"
        self.info_label.config(text=f"↩ Đã mở lại script lúc tắt ({data.get('saved', '?')}, {len(acts)} lệnh), "
                                    f"đang ở {where}{shot}.")

    def on_close(self):
        self._recording = False
        if self._rec_proc:
            try:
                self._rec_proc.terminate()
            except Exception:
                pass
        self._test_stop.set()
        self._autosave(force_screen=True)
        if SCRCPY_OK:
            try:
                _SL.close_all()
            except Exception:
                pass
        self.destroy()


if __name__ == "__main__":
    try:
        if not PIL_AVAILABLE:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Thiếu thư viện", "Cần cài Pillow:\n\npip install pillow\n\n"
                                                   "Mở CMD và chạy lệnh trên, rồi mở lại tool.")
            root.destroy()
            sys.exit(1)
        app = RecorderApp()
        if not CV2_AVAILABLE:
            app.after(1500, lambda: offer_pip_install(
                app, ["opencv-python", "numpy"],
                "Coord chưa có OpenCV → không nhận diện được ảnh (WAIT_TAP_IF / TAP_IF / FIND_TAP luôn báo 'không thấy').",
                _reload_cv2))
        app.mainloop()
    except Exception:
        import traceback
        err = traceback.format_exc()
        try:
            root = tk.Tk()
            root.withdraw()
            messagebox.showerror("Lỗi mở tool", err[:800])
            root.destroy()
        except Exception:
            print(err)
            input("Nhan Enter de dong...")
