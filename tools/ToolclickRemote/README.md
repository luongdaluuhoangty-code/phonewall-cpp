# Toolclick Remote (app Android)

App điều khiển toolclick từ điện thoại, dùng được cả khi ở xa PC.

## Chức năng
- Danh sách máy: tên, model, trạng thái (đang chạy / rảnh / mất kết nối), script, server, cấp, dòng log mới nhất, ô lọc.
- Chạy tất cả (chọn script) / Dừng tất cả.
- Từng máy: Start/Stop, đổi script, bật/tắt Loop, sửa Server / Cấp / Gmail / Note (đồng bộ 2 chiều với toolclick), xem 40 dòng log.
- Xem màn hình máy (tự cập nhật ~1 giây/lần), chạm lên ảnh để tap, kéo để vuốt, nút Back / Home / Đa nhiệm.
- Thông báo trên điện thoại: mất kết nối, idle, hẹn giờ, tin từ máy phụ.

## Bước 1 — Bật Remote trên toolclick (PC)
1. Chạy `toolclick.py` bản v2.2, bấm **📱 Remote**.
2. Tick **Bật điều khiển từ xa**, giữ cổng `8766`, bấm **Lưu & Áp dụng**.
   Windows sẽ hỏi tường lửa: chọn **Allow** (cho mạng Private).
3. Bấm **Copy mã kết nối**. Gửi mã này sang điện thoại, ví dụ qua Zalo hoặc Telegram “Cloud của tôi”.

## Bước 2 — Kết nối từ xa bằng Tailscale (miễn phí)
1. Cài Tailscale trên PC (tailscale.com/download) và trên điện thoại (CH Play), đăng nhập **cùng một tài khoản**.
2. Mở lại cửa sổ 📱 Remote. Địa chỉ `http://100.x.x.x:8766` có ghi “Tailscale” là địa chỉ dùng từ xa.
3. **Không** mở cổng 8766 trên router: ai có token là điều khiển được toàn bộ máy.

## Bước 3 — Build APK
Cách dễ nhất là dùng Android Studio (miễn phí):
1. Cài Android Studio (developer.android.com/studio).
2. **File → Open** → chọn thư mục `ToolclickRemote`. Lần đầu mở, Android Studio tự tải Gradle và SDK, mất khoảng 5–15 phút.
3. Menu **Build → Build App Bundle(s) / APK(s) → Build APK(s)**.
4. Khi build xong, bấm **locate**. File nằm ở `app/build/outputs/apk/debug/app-debug.apk`.
5. Chép file APK sang điện thoại và cài. Điện thoại sẽ hỏi “cho phép cài ứng dụng không rõ nguồn”: chọn Cho phép.

Nếu Android Studio đề nghị nâng cấp Gradle hoặc AGP, cứ đồng ý.

Build bằng dòng lệnh (khi đã có Android SDK): `gradlew.bat assembleDebug`.

## Bước 4 — Dùng app
1. Mở app, dán mã kết nối vào ô **Địa chỉ**. App tự tách địa chỉ và token. Bấm **Kiểm tra & Lưu**.
2. Muốn nhận cảnh báo thì bật **Nhận thông báo** và cho phép thông báo.
   Nếu thông báo bị trễ, vào Cài đặt điện thoại → Pin → cho app **Không giới hạn**.

## Hẹn giờ (v1.1)
- Mở bằng nút 🔔 trên màn hình danh sách máy, hoặc bấm **⏰ Hẹn giờ cho máy này** trong màn hình chi tiết máy.
- Chọn **Sau … phút** hoặc **Lúc giờ:phút**. Nếu giờ nhập vào đã qua trong hôm nay, hẹn tự chuyển sang ngày mai. Mỗi máy chỉ giữ 1 hẹn, giống trên toolclick.
- Mỗi hẹn được lưu **ở cả hai nơi**:
  - **Trên toolclick:** lưu trong config, tắt rồi mở lại vẫn còn. Hẹn bị lỡ dưới 6 giờ sẽ được gửi bù kèm chữ "trễ".
  - **Trên điện thoại:** đặt báo thức Android, nên tới giờ điện thoại tự kêu **kể cả khi PC hoặc toolclick đã tắt**. Hẹn đặt trên PC cũng được kéo về điện thoại mỗi phút (khi đã bật "Nhận thông báo").
- Nếu PC và điện thoại cùng báo một hẹn, thông báo chỉ hiện 1 lần.
- Hẹn tạo lúc mất kết nối vẫn kêu trên điện thoại, và sẽ tự đồng bộ lên toolclick khi kết nối lại.

**Âm thanh & rung** (trong màn hình Kết nối toolclick, bấm ⚙):
- Chuông báo thức (mặc định): dùng âm lượng báo thức, nên vẫn kêu khi điện thoại để chế độ rung hoặc im lặng.
- Âm báo mặc định, nhạc tự chọn (chọn từ nhạc chuông của máy), hoặc không kêu.
- Bật/tắt rung, và tuỳ chọn **kêu lặp lại tới khi mở thông báo**.
- Bấm **🔔 Thử thông báo** để nghe thử.

Lưu ý trên điện thoại:
- Cho phép **Thông báo** và **Báo thức & lời nhắc** khi app hỏi. Trên Android 12 trở lên, vào Cài đặt → Ứng dụng → Toolclick Remote → Báo thức & lời nhắc.
- Samsung: vào Cài đặt → Pin → giới hạn sử dụng nền, đặt app là **Không giới hạn**, để hẹn không bị trễ.
- Nếu "Buộc dừng" app, Android sẽ xoá báo thức. Mở lại app là báo thức được đặt lại.

## Bảo mật
- Token có 32 ký tự ngẫu nhiên và được lưu mã hóa trên PC. Một IP thử sai 10 lần sẽ bị khóa 5 phút.
- Nếu lộ token: vào 📱 Remote → **Tạo mới** → **Lưu & Áp dụng**, rồi nhập lại mã kết nối trên app.
- Từ app chỉ chọn được script nằm trong “Thư mục script” của toolclick, không chọn được file khác trên PC.
- Kết nối dùng HTTP. Khi đi qua Tailscale, đường truyền đã được mã hóa.

## API (để tham khảo)
Mọi request cần header `Authorization: Bearer <token>`.

| Method | Đường dẫn | Ghi chú |
|---|---|---|
| GET | /api/ping | kiểm tra kết nối |
| GET | /api/devices | danh sách máy + tóm tắt |
| GET | /api/scripts | tên các script |
| GET | /api/events?since=ID&wait=25 | thông báo mới (chờ tối đa 25 giây) |
| POST | /api/start_all `{"script": "a.txt"}` | |
| POST | /api/stop_all | |
| POST | /api/devices/{serial}/start, /stop | |
| POST | /api/devices/{serial}/config | `script, loop, server, level, gmail, note` |
| GET | /api/devices/{serial}/screen?max_w=720 | ảnh JPEG; header `X-Device-Width/Height` |
| POST | /api/devices/{serial}/tap `{"x","y"}` | |
| POST | /api/devices/{serial}/swipe `{"x1","y1","x2","y2","dur"}` | |
| GET | /api/reminders | danh sách hẹn giờ |
| POST | /api/reminders `{"id","serial","msg","fire_at"}` | tạo/sửa hẹn (fire_at = giây epoch) |
| POST | /api/reminders/{id}/delete | xoá hẹn |
| POST | /api/devices/{serial}/key `{"key": "BACK/HOME/RECENT/MENU/ENTER"}` | |
