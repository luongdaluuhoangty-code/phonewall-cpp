// Wifi.h — xem/điều khiển điện thoại qua WiFi (adb tcpip), không cần cáp.
//   S9/S9+/Note 8/Note 9 (Android ≤ 10) không có "Wireless debugging" → dùng cách cũ:
//   cắm USB 1 lần → bật adb tcpip 5555 → adb connect IP:5555 → rút cáp vẫn xem được.
//   Máy khởi động lại thì chế độ WiFi tắt → cắm USB lại, PhoneWall tự bật lại WiFi.
//   Danh sách máy WiFi lưu ở wifi_devices.json cạnh PhoneWall.exe.
#pragma once
#include "Tools.h"

#include <QList>
#include <QString>
#include <QStringList>

namespace Wifi {

constexpr int kPort = 5555;

struct Entry {
    QString usb;     // serial khi cắm cáp (dùng cho nhóm / tên máy / ẩn ô trùng)
    QString addr;    // IP:cổng
};

bool isWifiSerial(const QString &serial);          // "192.168.1.5:5555", "adb-xxx._adb-tls-connect._tcp"
QList<Entry> saved();
QString usbOf(const QString &wifiSerial);          // serial USB của máy WiFi (rỗng nếu không biết)
QString addrOfUsb(const QString &usbSerial);       // IP:cổng đã lưu của máy USB (rỗng nếu chưa)

// Bỏ các serial USB đang chạy song song qua WiFi → mỗi máy chỉ 1 ô. Không gọi adb (an toàn ở mọi luồng).
QStringList dedup(const QStringList &online, QStringList *hiddenUsb = nullptr);

Outcome enable(const QString &usbSerial, const LogFn &step);   // USB → WiFi
Outcome connectAddr(QString addr, const LogFn &step);          // thêm máy bằng IP (máy đã bật tcpip)
Outcome disable(const QString &serial);                        // bỏ WiFi, máy về lại USB
bool reconnect(const QString &addr);                           // nối lại nhanh (vòng tự nối lại)

} // namespace Wifi
