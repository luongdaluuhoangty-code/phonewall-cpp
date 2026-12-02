# PhoneWall (C++)

Xem & điều khiển nhiều điện thoại Android trên PC (Qt6 + FFmpeg + scrcpy-server).

## Lấy file chạy
GitHub → tab **Actions** → lần chạy mới nhất (dấu ✓ xanh) → mục **Artifacts** → tải `PhoneWall-win64.zip`.

## Cài
Giải nén toàn bộ vào cùng thư mục với bản Python (vd. `D:\view`), sao cho cạnh `PhoneWall.exe` có:
- `scrcpy-server` (file server của scrcpy v5.0.1)
- `adb.exe` + `AdbWinApi.dll` + `AdbWinUsbApi.dll` (hoặc adb_gui_config.json trỏ tới adb)
- `groups.json` (nhóm máy, dùng chung với bản Python)

Tên máy dùng chung với toolclick / Coord / bản Python qua `%USERPROFILE%\toolclick_shared\device_names.json`.

## Giai đoạn 1
Lưới máy, khung máy to, chạm/phím/chữ, Đồng bộ, Nhóm, tên máy, độ nét tự động, đo hiệu năng.
Mạng USB / proxy / cài APK vẫn dùng bản Python.
