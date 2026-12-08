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
} // namespace

namespace Adb {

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
    return r;
}

QString shell(const QString &serial, const QString &cmd, int timeoutMs)
{
    return run(serial, {"shell", cmd}, timeoutMs).text();
}

QStringList listDevices()
{
    QStringList out;
    for (int port : kScanPorts) {
        if (port != 5037 && !Net::isAdbServer(port))
            continue;                                   // không tự bật server mới tranh máy
        Result r = run(QString(), {"-P", QString::number(port), "devices"}, port == 5037 ? 6000 : 2500);
        if (port == 5037 && !QString::fromUtf8(r.out).contains("List of devices")) {
            logAdbError(QString("adb -P %1 devices lỗi: %2 → thử lại").arg(port).arg(r.text().left(300)));
            r = run(QString(), {"-P", QString::number(port), "devices"}, 15000);   // server đang khởi động lại
        }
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
