#include "Adb.h"
#include "Net.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMap>
#include <QMutex>
#include <QProcess>
#include <QRegularExpression>

#include <atomic>
#include <thread>

#ifdef _WIN32
#include <windows.h>
#endif

namespace {
QMutex g_mutex;
QMap<QString, int> g_ports;           // serial -> cổng adb server giữ máy đó
QStringList g_cache;
qint64 g_cacheTime = 0;
QMutex g_cacheMutex;
const int kScanPorts[] = {5037};   // MỘT adb server chung cho mọi tool (không dùng 5038..5043)
} // namespace

namespace {
void logAdbError(const QString &msg)
{
    static QMutex m;
    QMutexLocker l(&m);
    QFile f(QCoreApplication::applicationDirPath() + "/logs/adb.log");
    if (f.size() > 2 * 1024 * 1024)
        f.remove();
    if (f.open(QIODevice::Append | QIODevice::Text))
        f.write((QDateTime::currentDateTime().toString("yyyy-MM-dd HH:mm:ss ") + msg + "\n").toUtf8());
}
std::function<void(const QString &)> g_logger;
QMutex g_loggerMutex;
qint64 g_lastWarn = 0;

void uiLog(const QString &msg)
{
    logAdbError(msg);
    QMutexLocker l(&g_loggerMutex);
    if (g_logger)
        g_logger(msg);
}

std::atomic<qint64> g_massDropMs{0};
// lệnh adb làm máy ngắt kết nối (PhoneWall chạy) — in ra khi rớt hàng loạt để biết có phải do chính PhoneWall
struct Disrupt { qint64 t; QString serial, cmd; };
QList<Disrupt> g_disrupts;
QMutex g_disruptMutex;

void noteDisrupt(const QString &serial, const QStringList &args)
{
    static const QStringList kCmds = {"tcpip", "usb", "reconnect", "disconnect", "kill-server", "start-server", "reboot", "root", "unroot"};
    if (args.isEmpty() || !kCmds.contains(args.first()))
        return;
    QMutexLocker l(&g_disruptMutex);
    g_disrupts.append({QDateTime::currentMSecsSinceEpoch(), serial, args.join(' ')});
    while (g_disrupts.size() > 50)
        g_disrupts.removeFirst();
}

QString recentDisrupts(qint64 withinMs)
{
    QMutexLocker l(&g_disruptMutex);
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    QStringList out;
    for (const Disrupt &d : g_disrupts)
        if (now - d.t < withinMs)
            out << QString("%1s trước: adb %2%3").arg((now - d.t) / 1000).arg(d.serial.isEmpty() ? QString() : "-s " + d.serial + " ").arg(d.cmd);
    return out.join("; ");
}

std::function<QString()> &dropInfo()      // hàm-static: an toàn khi file khác đăng ký lúc khởi tạo tĩnh
{
    static std::function<QString()> f;
    return f;
}
const qint64 g_appStart = QDateTime::currentMSecsSinceEpoch();   // lúc mở PhoneWall
int g_lastCount = 0;

// Ghi các adb.exe đang chạy (đường dẫn, lúc bật, lệnh) + các python đang chạy → biết tool nào bật lại / tắt adb.
void logProcesses()
{
    std::thread([] {
#ifdef _WIN32
        QProcess p;
        Adb::hideWindow(p);
        p.start("powershell", {"-NoProfile", "-Command",
                               "[Console]::OutputEncoding = [Text.Encoding]::UTF8;"
                               // adb mọi tên (HD-Adb, nox_adb, adb của phần mềm khác...), python, scrcpy, phần mềm điện thoại
                               // + tiến trình đang NGHE cổng 5030-5070 (adb server lạ) → tìm ai giành máy USB
                               "$l = @(Get-NetTCPConnection -State Listen -ErrorAction SilentlyContinue | Where-Object { $_.LocalPort -ge 5030 -and $_.LocalPort -le 5070 });"
                               "$lp = @($l | ForEach-Object { $_.OwningProcess });"
                               "Get-CimInstance Win32_Process | Where-Object { $_.Name -match 'adb|python|^py\\.exe|scrcpy|vysor|sidesync|smartswitch|xiaowei|toolclick|coord|airdroid|mobizen|apowersoft|wondershare|droid' -or ($lp -contains $_.ProcessId -and $_.Name -ne 'svchost.exe') } | "
                               "ForEach-Object { $id = $_.ProcessId; $ports = ($l | Where-Object { $_.OwningProcess -eq $id } | ForEach-Object { $_.LocalPort }) -join ',';"
                               " $_.Name + ' PID ' + $id + ' bật lúc ' + $(if ($_.CreationDate) { $_.CreationDate.ToString('HH:mm:ss') } else { '?' }) + $(if ($ports) { ' NGHE cổng ' + $ports } else { '' }) + ': ' + $_.ExecutablePath + '  [' + $_.CommandLine + ']' }"});
        if (p.waitForFinished(15000)) {
            const QString o = QString::fromUtf8(p.readAllStandardOutput()).trimmed();
            uiLog("Tiến trình adb/python/phần mềm điện thoại đang chạy trên PC (adb server = dòng có 'fork-server'; "
                  "chương trình nào khác cũng có adb / NGHE cổng 50xx = đang GIÀNH máy USB với PhoneWall → tắt nó):\n" +
                  (o.isEmpty() ? QString("(không có)") : o) +
                  "\nPhoneWall dùng: " + Adb::exe() + " — mọi tool phải dùng CÙNG 1 file adb.exe và KHÔNG được kill-server / taskkill adb");
        }
#endif
    }).detach();
}

// Lúc rớt hàng loạt: Windows còn thấy điện thoại không + sự kiện cắm/rút thiết bị 2 phút gần đây.
// Windows cũng mất máy / có sự kiện cắm lại USB = USB reset (hub, cổng, nguồn, driver USB).
// Windows vẫn thấy máy mà adb không = lỗi driver ADB / adb.
void logUsbState()
{
    std::thread([] {
#ifdef _WIN32
        QProcess p;
        Adb::hideWindow(p);
        p.start("powershell", {"-NoProfile", "-Command",
                               "[Console]::OutputEncoding = [Text.Encoding]::UTF8;"
            "$d = @(Get-PnpDevice -PresentOnly -ErrorAction SilentlyContinue | Where-Object { $_.FriendlyName -match 'ADB|Android|SAMSUNG Mobile|Galaxy|SC-02K|SCV38|SM-G' });"
            "'Windows đang thấy ' + $d.Count + ' thiết bị điện thoại/ADB (' + (($d | Group-Object Status | ForEach-Object { $_.Name + ':' + $_.Count }) -join ', ') + ')';"
            "$e = @(Get-WinEvent -FilterHashtable @{LogName='Microsoft-Windows-Kernel-PnP/Configuration'; StartTime=(Get-Date).AddMinutes(-2)} -ErrorAction SilentlyContinue);"
            "'Sự kiện thiết bị Windows 2 phút qua: ' + $e.Count;"
            "$e | Select-Object -First 12 | ForEach-Object { '  ' + $_.TimeCreated.ToString('HH:mm:ss') + ' #' + $_.Id + ' ' + (($_.Message -split [char]10)[0]).Trim() + ' ' + $(if ($_.Properties.Count) { $_.Properties[0].Value } else { '' }) };"
            "$u = @(Get-WinEvent -FilterHashtable @{LogName='System'; StartTime=(Get-Date).AddMinutes(-2)} -ErrorAction SilentlyContinue | Where-Object { $_.ProviderName -match 'USB|Kernel-PnP|Kernel-Power' });"
            "$u | Select-Object -First 8 | ForEach-Object { '  System ' + $_.TimeCreated.ToString('HH:mm:ss') + ' ' + $_.ProviderName + ' #' + $_.Id + ': ' + (($_.Message -split [char]10)[0]).Trim() }"});
        if (p.waitForFinished(25000)) {
            const QString o = QString::fromUtf8(p.readAllStandardOutput()).trimmed();
            uiLog("USB phía Windows lúc rớt (có sự kiện 'USB\\VID_04E8...' = Windows thấy máy bị rút/cắm lại = USB reset, không phải adb):\n" +
                  (o.isEmpty() ? QString("(không đọc được)") : o));
        }
#endif
    }).detach();
}

// adb server 5037 bị tắt/bật lại → mọi máy rớt cùng lúc. Ghi rõ lý do + các adb.exe đang chạy (đường dẫn)
// để biết tool nào dùng adb khác phiên bản / kill-server.
void checkServerRestart(const QByteArray &outErr)
{
    const QString t = QString::fromUtf8(outErr);
    const bool mismatch = t.contains("doesn't match this client") || t.contains("does not match this client");
    const bool restarted = t.contains("daemon not running") || t.contains("daemon started successfully") ||
                           t.contains("starting now at");
    if (!mismatch && !restarted)
        return;
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    {
        QMutexLocker l(&g_loggerMutex);
        if (now - g_lastWarn < 20000)
            return;
        g_lastWarn = now;
    }
    QString line;
    for (const QString &l : t.split('\n'))
        if (l.contains("match") || l.contains("daemon") || l.contains("killing"))
            line += l.trimmed() + " | ";
    if (!mismatch && now - g_appStart < 30000) {   // vừa mở PhoneWall, chưa có server → tự bật: bình thường
        uiLog("adb server chưa chạy → PhoneWall đã bật adb server (máy sẽ hiện dần trong ~30-60 giây)");
        return;
    }
    uiLog(mismatch ? "⚠ ADB KHÁC PHIÊN BẢN đang tranh server 5037 (tool khác dùng adb.exe khác) → mọi máy rớt: " + line
                   : "⚠ adb server 5037 vừa bị TẮT rồi bật lại (có tool khác kill-server / dùng adb khác phiên bản) → mọi máy rớt: " + line);
    logProcesses();
}
} // namespace

namespace Adb {

void setLogger(std::function<void(const QString &)> fn)
{
    QMutexLocker l(&g_loggerMutex);
    g_logger = std::move(fn);
}

qint64 lastMassDropMs() { return g_massDropMs; }

void setDropInfo(std::function<QString()> fn) { dropInfo() = std::move(fn); }

QString versionInfo()
{
    Result r = run(QString(), {"version"}, 10000);
    QString v;
    for (const QString &l : r.text().split('\n'))
        if (l.startsWith("Android Debug Bridge") || l.startsWith("Version") || l.startsWith("Installed as"))
            v += " · " + l.trimmed();
    return exe() + (v.isEmpty() ? " · (không đọc được phiên bản: " + r.text().left(120) + ")" : v);
}

QString exe()
{
    static QString cached;
    static QMutex m;
    QMutexLocker lock(&m);
    if (!cached.isEmpty())
        return cached;
    const QString here = QCoreApplication::applicationDirPath();
    QString env = qEnvironmentVariable("ADB");
    if (!env.isEmpty())
        return cached = env;
    // 1) adb_path trong adb_gui_config.json (toolclick lưu khi bấm Apply)
    QFile f(here + "/adb_gui_config.json");
    if (f.open(QIODevice::ReadOnly)) {
        QString p = QJsonDocument::fromJson(f.readAll()).object().value("adb_path").toString().trimmed();
        p.remove('"');
        if (!p.isEmpty() && p.compare("adb", Qt::CaseInsensitive) != 0 && p.compare("adb.exe", Qt::CaseInsensitive) != 0) {
            if (QFileInfo(p).isDir())
                p = QDir(p).filePath("adb.exe");
            if (QFileInfo::exists(p))
                return cached = p;
        }
    }
    // 2) C:/platform-tools/adb.exe  3) adb.exe cạnh PhoneWall.exe  4) adb trong PATH
    const QString pt = "C:/platform-tools/adb.exe";
    if (QFileInfo::exists(pt))
        return cached = pt;
    if (QFileInfo::exists(here + "/adb.exe"))
        return cached = here + "/adb.exe";
    return cached = "adb";
}

int portOf(const QString &serial)
{
    QMutexLocker lock(&g_mutex);
    return g_ports.value(serial, 5037);
}

QStringList base(const QString &serial)
{
    QStringList a;
    if (serial.isEmpty())
        return a;
    int port = portOf(serial);
    if (port != 5037)
        a << "-P" << QString::number(port);
    a << "-s" << serial;
    return a;
}

void hideWindow(QProcess &p)
{
#ifdef _WIN32
    p.setCreateProcessArgumentsModifier([](QProcess::CreateProcessArguments *args) {
        args->flags |= CREATE_NO_WINDOW;
    });
#else
    Q_UNUSED(p);
#endif
}

Result run(const QString &serial, const QStringList &args, int timeoutMs)
{
    Result r;
    noteDisrupt(serial, args);
    QProcess p;
    hideWindow(p);
    p.start(exe(), base(serial) + args);
    if (!p.waitForStarted(5000)) {
        r.err = "không chạy được adb: " + exe().toUtf8();
        return r;
    }
    if (!p.waitForFinished(timeoutMs)) {
        p.kill();
        p.waitForFinished(2000);
        r.err = "hết thời gian chờ";
        return r;
    }
    r.code = p.exitCode();
    r.out = p.readAllStandardOutput();
    r.err = p.readAllStandardError();
    checkServerRestart(r.err + r.out);
    return r;
}

QString shell(const QString &serial, const QString &cmd, int timeoutMs)
{
    return run(serial, {"shell", cmd}, timeoutMs).text();
}

QStringList listDevices()
{
    QStringList out;
    bool answered = false;
    QString raw;
    for (int port : kScanPorts) {
        if (port != 5037 && !Net::isAdbServer(port))
            continue;                                   // không tự bật server mới tranh máy
        Result r = run(QString(), {"-P", QString::number(port), "devices"}, port == 5037 ? 6000 : 2500);
        if (port == 5037 && !QString::fromUtf8(r.out).contains("List of devices")) {
            logAdbError(QString("adb -P %1 devices lỗi: %2 → thử lại").arg(port).arg(r.text().left(300)));
            r = run(QString(), {"-P", QString::number(port), "devices"}, 15000);   // server đang khởi động lại
        }
        if (QString::fromUtf8(r.out).contains("List of devices"))
            answered = true;
        else if (port == 5037)
            logAdbError(QString("adb devices vẫn lỗi sau khi thử lại: %1 → giữ danh sách cũ").arg(r.text().left(300)));
        raw += QString::fromUtf8(r.out + r.err).trimmed();
        const QStringList lines = QString::fromUtf8(r.out).split('\n');
        for (int i = 1; i < lines.size(); ++i) {
            const QStringList parts = lines[i].simplified().split(' ');
            if (parts.size() >= 2 && parts[1] == "device" && !out.contains(parts[0])) {
                out << parts[0];
                QMutexLocker lock(&g_mutex);
                g_ports[parts[0]] = port;
            }
        }
    }
    if (!answered) {
        // adb treo / lỗi: KHÔNG coi là 0 máy (nếu không mọi máy tưởng bị rút cáp) → giữ danh sách cũ
        const qint64 now = QDateTime::currentMSecsSinceEpoch();
        bool warn = false;
        {
            QMutexLocker l(&g_loggerMutex);
            if (now - g_lastWarn >= 20000) {
                g_lastWarn = now;
                warn = true;
            }
        }
        if (warn)
            uiLog("⚠ adb server 5037 KHÔNG TRẢ LỜI (treo > 20 giây) → giữ danh sách máy cũ, không báo rút cáp. Lỗi: " + raw.left(200));
        QMutexLocker lock(&g_cacheMutex);
        g_cacheTime = now;                              // không hỏi dồn dập khi adb đang treo
        return g_cache;
    }
    {
        QMutexLocker l(&g_loggerMutex);
        const int before = g_lastCount;
        g_lastCount = out.size();
        if (before >= 3 && out.size() <= before / 4) {
            const qint64 now = QDateTime::currentMSecsSinceEpoch();
            g_massDropMs = now;
            if (now - g_lastWarn >= 20000) {
                g_lastWarn = now;
                l.unlock();
                QString lst = raw;
                lst.replace(QRegularExpression("\\s*\\n\\s*"), " | ");
                uiLog(QString("⚠ adb báo mất %1 → %2 máy CÙNG LÚC. Nếu dòng 'fork-server' bên dưới bật từ trước → adb server KHÔNG bị tắt, "
                              "mà USB ngắt hết máy cùng lúc (hub mất nguồn / Windows tắt USB tiết kiệm điện) hoặc máy chuyển 'offline'. "
                              "PhoneWall tự nối lại khi máy hiện lại. adb devices: %3")
                          .arg(before).arg(out.size()).arg(lst.left(1500)));
                if (dropInfo())
                    uiLog(dropInfo()() + " → 2 phút tới mở phiên TỪNG MÁY (chậm) để tránh rớt lặp lại");
                const QString dis = recentDisrupts(30000);
                logUsbState();
                uiLog("Lệnh adb gây ngắt do PhoneWall chạy trong 30 giây trước: " +
                      (dis.isEmpty() ? QString("(không có → KHÔNG phải do PhoneWall; tắt thử toolclick / Coord / tool Python xem còn rớt không)") : dis));
                logProcesses();
            }
        }
    }
    QMutexLocker lock(&g_cacheMutex);
    g_cache = out;
    g_cacheTime = QDateTime::currentMSecsSinceEpoch();
    return out;
}

QStringList listDevicesCached(int maxAgeMs)
{
    {
        QMutexLocker lock(&g_cacheMutex);
        if (QDateTime::currentMSecsSinceEpoch() - g_cacheTime < maxAgeMs)
            return g_cache;
    }
    static QMutex scanMutex;                            // nhiều máy cùng chờ → chỉ 1 lần gọi adb
    QMutexLocker lock(&scanMutex);
    {
        QMutexLocker l2(&g_cacheMutex);
        if (QDateTime::currentMSecsSinceEpoch() - g_cacheTime < maxAgeMs)
            return g_cache;
    }
    return listDevices();
}

} // namespace Adb
