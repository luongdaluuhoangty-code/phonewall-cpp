#include "Wifi.h"
#include "Adb.h"
#include "Store.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QFile>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMutex>
#include <QRegularExpression>
#include <QSaveFile>
#include <QSet>
#include <QThread>

namespace {
QMutex g_mtx;
QList<Wifi::Entry> g_list;
bool g_loaded = false;

QString path() { return QCoreApplication::applicationDirPath() + "/wifi_devices.json"; }

void loadLocked()
{
    if (g_loaded)
        return;
    g_loaded = true;
    QFile f(path());
    if (!f.open(QIODevice::ReadOnly))
        return;
    for (const auto &v : QJsonDocument::fromJson(f.readAll()).object().value("devices").toArray()) {
        const QJsonObject o = v.toObject();
        Wifi::Entry e{o.value("usb").toString(), o.value("addr").toString()};
        if (!e.addr.isEmpty())
            g_list << e;
    }
}

void saveLocked()
{
    QJsonArray arr;
    for (const auto &e : g_list)
        arr.append(QJsonObject{{"usb", e.usb}, {"addr", e.addr}});
    QSaveFile f(path());
    if (f.open(QIODevice::WriteOnly)) {
        f.write(QJsonDocument(QJsonObject{{"devices", arr}}).toJson(QJsonDocument::Indented));
        f.commit();
    }
}

void remember(const QString &usb, const QString &addr)
{
    QMutexLocker l(&g_mtx);
    loadLocked();
    for (int i = g_list.size() - 1; i >= 0; --i)          // 1 máy chỉ 1 địa chỉ, 1 địa chỉ chỉ 1 máy
        if ((!usb.isEmpty() && g_list[i].usb == usb) || g_list[i].addr == addr)
            g_list.removeAt(i);
    g_list << Wifi::Entry{usb, addr};
    saveLocked();
}

void sleepMs(int ms) { QThread::msleep(static_cast<unsigned long>(ms)); }

QString normAddr(QString a)
{
    a = a.trimmed();
    if (!a.isEmpty() && !a.contains(':'))
        a += ":" + QString::number(Wifi::kPort);
    return a;
}

// IP của máy trên WiFi (wlan0); rỗng nếu chưa vào mạng WiFi nào
QString phoneIp(const QString &serial)
{
    static const QRegularExpression inet("inet (\\d+\\.\\d+\\.\\d+\\.\\d+)");
    QRegularExpressionMatch m = inet.match(Adb::shell(serial, "ip -f inet addr show wlan0", 8000));
    if (m.hasMatch())
        return m.captured(1);
    static const QRegularExpression src("wlan0.*src (\\d+\\.\\d+\\.\\d+\\.\\d+)");
    m = src.match(Adb::shell(serial, "ip route", 8000));
    return m.hasMatch() ? m.captured(1) : QString();
}

bool isOnline(const QString &serial)
{
    return Adb::listDevices().contains(serial);
}

// adb connect; true nếu adb báo đã nối
bool adbConnect(const QString &addr, QString *out = nullptr)
{
    Adb::run(QString(), {"disconnect", addr}, 4000);      // bỏ kết nối cũ đang "offline"
    const QString t = Adb::run(QString(), {"connect", addr}, 8000).text();
    if (out)
        *out = t;
    return t.contains("connected to", Qt::CaseInsensitive) && !t.contains("cannot", Qt::CaseInsensitive)
           && !t.contains("failed", Qt::CaseInsensitive);
}

bool waitOnline(const QString &serial, int sec)
{
    for (int i = 0; i < sec * 2; ++i) {
        if (isOnline(serial))
            return true;
        sleepMs(500);
    }
    return false;
}
} // namespace

namespace Wifi {

bool isWifiSerial(const QString &s)
{
    static const QRegularExpression ipPort("^\\d+\\.\\d+\\.\\d+\\.\\d+:\\d+$");
    return ipPort.match(s).hasMatch() || s.contains("._adb-tls-connect._tcp");
}

QList<Entry> saved()
{
    QMutexLocker l(&g_mtx);
    loadLocked();
    return g_list;
}

QString usbOf(const QString &wifiSerial)
{
    for (const Entry &e : saved())
        if (e.addr == wifiSerial)
            return e.usb;
    return {};
}

QString addrOfUsb(const QString &usbSerial)
{
    for (const Entry &e : saved())
        if (e.usb == usbSerial)
            return e.addr;
    return {};
}

QStringList dedup(const QStringList &online, QStringList *hiddenUsb)
{
    QSet<QString> usbOnWifi;
    for (const Entry &e : saved())
        if (!e.usb.isEmpty() && online.contains(e.addr))
            usbOnWifi.insert(e.usb);
    QStringList out;
    for (const QString &s : online) {
        if (usbOnWifi.contains(s)) {
            if (hiddenUsb)
                *hiddenUsb << s;
            continue;
        }
        out << s;
    }
    return out;
}

Outcome enable(const QString &usbSerial, const LogFn &step)
{
    if (isWifiSerial(usbSerial))
        return {true, "máy này đang chạy qua WiFi rồi"};
    QString ip = phoneIp(usbSerial);
    if (ip.isEmpty()) {
        step("WiFi đang tắt → bật WiFi trên máy...");
        Tools::setPhoneWifi(usbSerial, true);          // Samsung hay bỏ qua "svc wifi" → tự gạt công tắc
        for (int i = 0; i < 15 && ip.isEmpty(); ++i) {
            sleepMs(1000);
            ip = phoneIp(usbSerial);
        }
        if (ip.isEmpty())
            return {false, "máy chưa vào mạng WiFi nào → mở Cài đặt > WiFi trên máy, chọn đúng WiFi của PC"};
    }
    const QString addr = ip + ":" + QString::number(kPort);
    step("IP " + ip + " → bật chế độ adb WiFi...");
    const QString t = Adb::run(usbSerial, {"tcpip", QString::number(kPort)}, 10000).text();
    if (t.contains("error", Qt::CaseInsensitive))
        return {false, "không bật được adb WiFi: " + t.right(100)};
    sleepMs(2500);                                        // adbd trên máy khởi động lại
    QString out;
    bool ok = false;
    for (int i = 0; i < 4 && !ok; ++i) {
        ok = adbConnect(addr, &out);
        if (!ok)
            sleepMs(1500);
    }
    if (!ok)
        return {false, "không nối được " + addr + " (" + out.right(80)
                           + ") → PC và điện thoại phải chung 1 mạng/router; tắt tường lửa chặn adb"};
    if (!waitOnline(addr, 10))
        return {false, addr + " nối rồi nhưng máy chưa sẵn sàng (xem máy có hỏi 'Cho phép gỡ lỗi USB' không)"};
    remember(usbSerial, addr);
    Names::setAlias(addr, Names::key(usbSerial));        // tên máy đi theo, toolclick / Coord thấy cùng tên
    return {true, "đã chạy qua WiFi " + addr + " — rút cáp được rồi"};
}

Outcome connectAddr(QString addr, const LogFn &step)
{
    addr = normAddr(addr);
    static const QRegularExpression ok("^\\d+\\.\\d+\\.\\d+\\.\\d+:\\d+$");
    if (!ok.match(addr).hasMatch())
        return {false, "địa chỉ không đúng dạng (ví dụ 192.168.1.23 hoặc 192.168.1.23:5555)"};
    step("đang nối " + addr + "...");
    QString out;
    if (!adbConnect(addr, &out))
        return {false, "không nối được " + addr + " (" + out.right(80)
                           + ") → máy phải đã bật adb WiFi (cắm USB rồi bấm 'Chuyển sang WiFi' 1 lần), cùng mạng với PC"};
    if (!waitOnline(addr, 10))
        return {false, addr + " chưa sẵn sàng (máy có hỏi 'Cho phép gỡ lỗi' không?)"};
    QString usb = usbOf(addr);
    if (usb.isEmpty())
        usb = Adb::shell(addr, "getprop ro.serialno", 8000).trimmed();   // Samsung: = serial khi cắm USB
    remember(usb, addr);
    if (!usb.isEmpty())
        Names::setAlias(addr, Names::key(usb));
    return {true, "đã nối " + addr};
}

Outcome disable(const QString &serial)
{
    QString addr = isWifiSerial(serial) ? serial : addrOfUsb(serial);
    if (addr.isEmpty())
        return {true, "máy không chạy WiFi"};
    {
        QMutexLocker l(&g_mtx);
        loadLocked();
        for (int i = g_list.size() - 1; i >= 0; --i)
            if (g_list[i].addr == addr)
                g_list.removeAt(i);
        saveLocked();
    }
    Adb::run(addr, {"usb"}, 6000);                        // máy tắt adb WiFi, về lại chế độ USB
    Adb::run(QString(), {"disconnect", addr}, 4000);
    return {true, "đã tắt WiFi (" + addr + "), máy về lại chế độ cắm cáp"};
}

bool reconnect(const QString &addr)
{
    return adbConnect(addr);
}

} // namespace Wifi
