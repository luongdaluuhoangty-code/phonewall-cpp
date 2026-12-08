#include "UsbNet.h"
#include "Adb.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QProcess>
#include <QRegularExpression>
#include <QSaveFile>
#include <QSettings>
#include <QStandardPaths>
#include <QTcpSocket>
#include <QThread>
#include <QXmlStreamReader>

#include <algorithm>
#include <memory>

namespace {
const char *kAppPkg = "com.genymobile.gnirehtet";
const char *kAppActivity = "com.genymobile.gnirehtet/.GnirehtetActivity";
const char *kDns = "8.8.8.8";
const char *kApkUrl = "https://github.com/Genymobile/gnirehtet/releases/download/v2.5.1/gnirehtet-java-v2.5.1.zip";

double nowS() { return QDateTime::currentMSecsSinceEpoch() / 1000.0; }
void sleepS(double s) { QThread::msleep(static_cast<unsigned long>(s * 1000)); }

void writeJson(const QString &path, const QJsonObject &o, bool indent)
{
    QSaveFile f(path);
    if (f.open(QIODevice::WriteOnly)) {
        f.write(QJsonDocument(o).toJson(indent ? QJsonDocument::Indented : QJsonDocument::Compact));
        f.commit();
    }
}

// mở kết nối tới host:port qua proxy (dùng cho Check proxy)
std::unique_ptr<QTcpSocket> proxyConnect(const Tools::Proxy &p, const QString &host, int port, int timeoutMs, QString *err)
{
    auto s = std::make_unique<QTcpSocket>();
    s->connectToHost(p.host, quint16(p.port));
    if (!s->waitForConnected(timeoutMs)) {
        *err = s->error() == QAbstractSocket::SocketTimeoutError ? "hết thời gian" : "không kết nối được proxy";
        return nullptr;
    }
    auto readN = [&](int n) -> QByteArray {
        QByteArray d;
        while (d.size() < n) {
            if (!s->bytesAvailable() && !s->waitForReadyRead(timeoutMs))
                break;
            d += s->read(n - d.size());
        }
        return d;
    };
    if (p.type == "socks5") {
        s->write(p.user.isEmpty() ? QByteArray("\x05\x01\x00", 3) : QByteArray("\x05\x02\x00\x02", 4));
        s->waitForBytesWritten(timeoutMs);
        QByteArray r = readN(2);
        if (r.size() < 2) {
            *err = "proxy không trả lời (chết / chưa whitelist IP PC?)";
            return nullptr;
        }
        if (r[0] != 5) {
            *err = "không phải SOCKS5";
            return nullptr;
        }
        if (r[1] == 2) {
            const QByteArray u = p.user.toUtf8(), pw = p.pass.toUtf8();
            s->write(QByteArray(1, 1) + char(u.size()) + u + char(pw.size()) + pw);
            r = readN(2);
            if (r.size() < 2 || r[1] != 0) {
                *err = "sai user:pass";
                return nullptr;
            }
        } else if (r[1] != 0) {
            *err = "SOCKS5 từ chối đăng nhập";
            return nullptr;
        }
        const QByteArray hb = host.toUtf8();
        QByteArray req("\x05\x01\x00\x03", 4);
        req += char(hb.size()) + hb + char((port >> 8) & 0xFF) + char(port & 0xFF);
        s->write(req);
        r = readN(4);
        if (r.size() < 4 || r[1] != 0) {
            *err = QString("SOCKS5 lỗi %1").arg(r.size() > 1 ? QString::number(int(r[1])) : QString("?"));
            return nullptr;
        }
        int n = 4;
        if (r[3] == 4)
            n = 16;
        else if (r[3] != 1) {
            const QByteArray l1 = readN(1);
            n = l1.isEmpty() ? 0 : int(quint8(l1[0]));
        }
        readN(n + 2);
    } else if (p.type == "socks4") {
        // SOCKS4a: không có mật khẩu, user (nếu có) gửi làm userid
        QByteArray req("\x04\x01", 2);
        req += char((port >> 8) & 0xFF);
        req += char(port & 0xFF);
        req += QByteArray("\x00\x00\x00\x01", 4);
        req += p.user.toUtf8() + QByteArray(1, 0) + host.toUtf8() + QByteArray(1, 0);
        s->write(req);
        const QByteArray r = readN(8);
        if (r.size() < 8) {
            *err = r.isEmpty() ? "proxy không trả lời (chết / chưa whitelist IP PC?)" : "không phải SOCKS4";
            return nullptr;
        }
        if (r[0] != 0) {
            *err = "không phải SOCKS4";
            return nullptr;
        }
        if (quint8(r[1]) != 0x5A) {
            *err = QString("SOCKS4 từ chối (mã %1)").arg(int(quint8(r[1])));
            return nullptr;
        }
    } else {
        QByteArray req = QString("CONNECT %1:%2 HTTP/1.1\r\nHost: %1:%2\r\n").arg(host).arg(port).toUtf8();
        if (!p.user.isEmpty())
            req += "Proxy-Authorization: Basic " + (p.user + ":" + p.pass).toUtf8().toBase64() + "\r\n";
        s->write(req + "\r\n");
        QByteArray head;
        while (!head.contains("\r\n\r\n") && head.size() < 16384) {
            if (!s->bytesAvailable() && !s->waitForReadyRead(timeoutMs))
                break;
            head += s->readAll();
        }
        const QString line = QString::fromLatin1(head.left(head.indexOf("\r\n")));
        if (line.contains(" 407")) {
            *err = "sai user:pass (407)";
            return nullptr;
        }
        if (!line.contains(" 200")) {
            *err = head.isEmpty() ? QString("proxy không trả lời (chết / chưa whitelist IP PC?)")
                 : !line.startsWith("HTTP/") ? QString("không phải proxy HTTP") : line.left(40);
            return nullptr;
        }
    }
    return s;
}

// Tiến trình đang NGHE cổng relay (relay cũ chạy ngầm không còn ghi trạng thái → relay mới không mở được cổng).
// Là python (relay cũ) → tắt. Chương trình khác → trả tên để báo.
QString freeRelayPorts(int first, int last)
{
    QProcess ns;
    Adb::hideWindow(ns);
    ns.start("netstat", {"-ano", "-p", "tcp"});
    ns.waitForFinished(8000);
    QSet<qint64> pids;
    const QString out = QString::fromLocal8Bit(ns.readAllStandardOutput());
    for (const QString &line : out.split('\n')) {
        const QStringList f = line.simplified().split(' ');
        if (f.size() < 5 || !f[3].toUpper().startsWith("LISTEN"))
            continue;
        const int port = f[1].section(':', -1).toInt();
        if (port >= first && port <= last)
            pids.insert(f[4].toLongLong());
    }
    QStringList others;
    for (qint64 pid : pids) {
        if (pid <= 0)
            continue;
        QProcess tl;
        Adb::hideWindow(tl);
        tl.start("tasklist", {"/FI", QString("PID eq %1").arg(pid), "/FO", "CSV", "/NH"});
        tl.waitForFinished(5000);
        const QString name = QString::fromLocal8Bit(tl.readAllStandardOutput()).section(',', 0, 0).remove('"').trimmed();
        if (name.toLower().startsWith("python") || name.toLower() == "py.exe") {   // không rõ tên → KHÔNG tắt
            QProcess k;
            Adb::hideWindow(k);
            k.start("taskkill", {"/PID", QString::number(pid), "/T", "/F"});
            k.waitForFinished(5000);
        } else {
            others << QString("%1 (PID %2)").arg(name).arg(pid);
        }
    }
    if (!pids.isEmpty())
        QThread::msleep(500);
    return others.join(", ");
}
} // namespace

UsbNet::UsbNet(LogFn log) : m_log(std::move(log)) { load(); }

QString UsbNet::dir() const { return QCoreApplication::applicationDirPath(); }

// ---------------------------------------------------------------- lưu trữ
void UsbNet::load()
{
    QMutexLocker l(&m_mtx);
    m_state = QJsonObject{{"slots", QJsonObject()}, {"proxies", QJsonObject()}, {"wanted", QJsonArray()}, {"per_relay", 25}};
    QFile f(dir() + "/usbnet.json");
    if (f.open(QIODevice::ReadOnly)) {
        const QJsonObject o = QJsonDocument::fromJson(f.readAll()).object();
        for (auto it = o.begin(); it != o.end(); ++it)
            m_state[it.key()] = it.value();
    }
    // file dùng chung với bản Python → có thể 2 máy trùng 1 cổng (máy sau lấy proxy/mạng của máy trước).
    // Giữ cổng cho máy đang dùng trước, máy trùng bỏ cổng → lần cấp sau nhận cổng mới.
    QJsonObject slotMap = m_state.value("slots").toObject(), fixed;
    QSet<int> used;
    QStringList order;
    for (const QJsonValue &v : m_state.value("wanted").toArray())
        if (slotMap.contains(v.toString()))
            order << v.toString();
    for (auto it = slotMap.begin(); it != slotMap.end(); ++it)
        if (!order.contains(it.key()))
            order << it.key();
    for (const QString &k : order) {
        const int sl = slotMap.value(k).toInt(-1);
        if (sl < 0 || used.contains(sl))
            continue;
        used.insert(sl);
        fixed[k] = sl;
    }
    if (fixed.size() != slotMap.size()) {
        m_state["slots"] = fixed;
        save();
    }
    // proxy lưu thêm ở file riêng của PhoneWall: bản Python ghi đè usbnet.json có thể làm mất proxy → lấy lại
    QFile bf(proxyBackupPath());
    if (bf.open(QIODevice::ReadOnly)) {
        const QJsonObject bak = QJsonDocument::fromJson(bf.readAll()).object().value("proxies").toObject();
        QJsonObject proxies = m_state.value("proxies").toObject();
        int restored = 0;
        for (auto it = bak.begin(); it != bak.end(); ++it)
            if (proxies.value(it.key()).toString().isEmpty() && !it.value().toString().isEmpty()) {
                proxies[it.key()] = it.value();
                ++restored;
            }
        if (restored) {
            m_state["proxies"] = proxies;
            save();
        }
    }
}

QString UsbNet::proxyBackupPath() const { return dir() + "/usbnet_proxies_pw.json"; }

void UsbNet::save()
{
    QMutexLocker l(&m_mtx);
    writeJson(dir() + "/usbnet.json", m_state, true);
    writeJson(proxyBackupPath(), QJsonObject{{"proxies", m_state.value("proxies").toObject()}}, true);
}

int UsbNet::perRelay()
{
    QMutexLocker l(&m_mtx);
    return std::max(1, m_state.value("per_relay").toInt(25));
}

void UsbNet::setPerRelay(int n)
{
    n = std::max(1, n);
    if (n == perRelay())
        return;
    const bool running = relaysRunning() > 0;
    {
        QMutexLocker l(&m_mtx);
        m_state["per_relay"] = n;
        save();
    }
    if (running) {                                   // chia lại cổng → bật lại relay
        stopRelays();
        ensureRelays();
    }
}

int UsbNet::slot(const QString &serial)
{
    QMutexLocker l(&m_mtx);
    QJsonObject slotMap = m_state.value("slots").toObject();
    if (!slotMap.contains(serial)) {
        QSet<int> used;
        for (const QJsonValue &v : slotMap)
            used.insert(v.toInt());
        int i = 0;
        while (used.contains(i))
            ++i;
        slotMap[serial] = i;
        m_state["slots"] = slotMap;
        save();
    }
    return slotMap.value(serial).toInt();
}

bool UsbNet::wanted(const QString &serial)
{
    QMutexLocker l(&m_mtx);
    return m_state.value("wanted").toArray().contains(serial);
}

QStringList UsbNet::wantedList()
{
    QMutexLocker l(&m_mtx);
    QStringList out;
    for (const QJsonValue &v : m_state.value("wanted").toArray())
        out << v.toString();
    return out;
}

// ---------------------------------------------------------------- proxy
QString UsbNet::proxyRaw(const QString &serial)
{
    QMutexLocker l(&m_mtx);
    return m_state.value("proxies").toObject().value(serial).toString();
}

std::optional<Tools::Proxy> UsbNet::setProxy(const QString &serial, const QString &raw)
{
    QMutexLocker l(&m_mtx);
    auto p = raw.trimmed().isEmpty() ? std::nullopt : Tools::parseProxy(raw);
    QJsonObject proxies = m_state.value("proxies").toObject();
    if (p)
        proxies[serial] = p->raw;
    else
        proxies.remove(serial);
    m_state["proxies"] = proxies;
    save();
    writeRelayCfg();
    return p;
}

void UsbNet::writeRelayCfg()
{
    QMutexLocker l(&m_mtx);
    QJsonObject ports;
    const QJsonObject slotMap = m_state.value("slots").toObject();
    const QJsonObject proxies = m_state.value("proxies").toObject();
    for (auto it = slotMap.begin(); it != slotMap.end(); ++it) {
        auto p = Tools::parseProxy(proxies.value(it.key()).toString());
        const QString key = QString::number(kBasePort + it.value().toInt());
        if (p)
            ports[key] = QJsonObject{{"type", p->type}, {"host", p->host}, {"port", p->port}, {"user", p->user}, {"pass", p->pass}};
        else if (!ports.contains(key))                   // không để máy không proxy xoá proxy của máy cùng cổng
            ports[key] = QJsonValue::Null;
    }
    writeJson(relayCfgPath(), QJsonObject{{"ports", ports}, {"block_udp_with_proxy", true}}, false);
}

Outcome UsbNet::checkProxy(const Tools::Proxy &proxy, QString *ip, int *ms, QString *ptype, int timeoutMs)
{
    // thử loại đang ghi trước, sai loại thì tự dò các loại còn lại (HTTP / SOCKS5 / SOCKS4)
    QStringList types{proxy.type};
    for (const QString &t : {QString("http"), QString("socks5"), QString("socks4")})
        if (!types.contains(t))
            types << t;
    QString lastErr = "lỗi", firstErr;
    *ptype = proxy.type;
    for (const QString &t : types) {
        Tools::Proxy p = proxy;
        p.type = t;
        for (const QString host : {QString("api.ipify.org"), QString("icanhazip.com")}) {
            const qint64 t0 = QDateTime::currentMSecsSinceEpoch();
            QString err;
            auto s = proxyConnect(p, host, 80, timeoutMs, &err);
            if (!s) {
                lastErr = err;
                if (firstErr.isEmpty())
                    firstErr = err;
                if (err.contains("user:pass")) {
                    *ptype = t;
                    return {false, err};
                }
                if (err.startsWith("không kết nối được") || err == "hết thời gian")
                    return {false, err};                          // không mở được cổng → loại nào cũng vậy
                break;
            }
            s->write(QString("GET / HTTP/1.1\r\nHost: %1\r\nUser-Agent: curl/8\r\nConnection: close\r\n\r\n").arg(host).toUtf8());
            QByteArray data;
            while (s->waitForReadyRead(timeoutMs) || s->bytesAvailable())
                data += s->readAll();
            data += s->readAll();
            *ms = int(QDateTime::currentMSecsSinceEpoch() - t0);
            const QString body = QString::fromLatin1(data.mid(data.indexOf("\r\n\r\n") + 4)).trimmed();
            QRegularExpressionMatch m = QRegularExpression("\\d+\\.\\d+\\.\\d+\\.\\d+|[0-9a-fA-F:]{6,}").match(body);
            if (m.hasMatch()) {
                *ip = m.captured(0);
                *ptype = t;
                return {true, *ip};
            }
            lastErr = "trả lời lạ";
        }
    }
    if (lastErr.startsWith("không phải") && !firstErr.isEmpty())
        lastErr = firstErr + " (đã thử HTTP / SOCKS5 / SOCKS4)";
    return {false, lastErr};
}

// ---------------------------------------------------------------- python + relay
QStringList UsbNet::pythonCmd()
{
    static QStringList cached;
    static QMutex m;
    QMutexLocker l(&m);
    if (!cached.isEmpty())
        return cached;
    const QString custom = QSettings("PhoneWall", "PhoneWall").value("python_path").toString().trimmed();
    if (!custom.isEmpty() && QFileInfo::exists(custom))
        return cached = QStringList{custom};
    QString py = QStandardPaths::findExecutable("python");
    if (!py.isEmpty() && !py.contains("WindowsApps", Qt::CaseInsensitive))
        return cached = QStringList{py};
    const QString launcher = QStandardPaths::findExecutable("py");
    if (!launcher.isEmpty())
        return cached = QStringList{launcher, "-3"};
    for (const QString &base : {qEnvironmentVariable("LOCALAPPDATA") + "/Programs/Python", qEnvironmentVariable("ProgramFiles"),
                                QString("C:")}) {
        QDir d(base);
        QStringList subs = d.entryList({"Python3*"}, QDir::Dirs, QDir::Name | QDir::Reversed);
        for (const QString &s : subs)
            if (QFileInfo::exists(d.filePath(s + "/python.exe")))
                return cached = QStringList{d.filePath(s + "/python.exe")};
    }
    if (!py.isEmpty())
        return cached = QStringList{py};
    return {};
}

QString UsbNet::pythonInfo()
{
    const QStringList c = pythonCmd();
    return c.isEmpty() ? QString("(không tìm thấy Python)") : c.join(' ');
}

QJsonObject UsbNet::readStatus(int shard)
{
    {
        QMutexLocker l(&m_mtx);
        auto it = m_stCache.find(shard);
        if (it != m_stCache.end() && nowS() - it->first < 0.8)    // nhiều ô cùng hỏi → đọc file 1 lần
            return it->second;
    }
    const QString path = QString("%1/usbnet_status_%2.json").arg(dir()).arg(shard);
    QJsonObject data;
    bool got = false;
    for (int i = 0; i < 3 && QFileInfo::exists(path); ++i) {
        QFile f(path);
        if (f.open(QIODevice::ReadOnly)) {
            QJsonParseError pe;
            QJsonDocument doc = QJsonDocument::fromJson(f.readAll(), &pe);
            if (pe.error == QJsonParseError::NoError) {
                data = doc.object();
                got = true;
                break;
            }
        }
        QThread::msleep(20);                                       // relay đang ghi đè file → thử lại
    }
    QMutexLocker l(&m_mtx);
    auto it = m_stCache.find(shard);
    if (!got && it != m_stCache.end() && !it->second.isEmpty() && nowS() - it->first < 5)
        return it->second;                                         // đọc hụt 1 lần → giữ trạng thái cũ
    m_stCache[shard] = {nowS(), data};
    return data;
}

bool UsbNet::relayAlive(int shard)
{
    const QJsonObject st = readStatus(shard);
    // relay ghi trạng thái mỗi giây; Windows đôi khi không cho ghi đè file lúc PhoneWall đang đọc → cho trễ tới 15 giây
    return !st.isEmpty() && nowS() - st.value("time").toDouble() < 15;
}

// File cấu hình riêng của PhoneWall: bản Python cũ ghi đè usbnet_relay_config.json (chỉ có proxy của nó)
// → relay mất proxy, máy đi thẳng mạng PC.
QString UsbNet::relayCfgPath() const { return dir() + "/usbnet_relay_config_pw.json"; }

// relay đang chạy có phải do PhoneWall bật (đọc đúng file cấu hình của PhoneWall) không
bool UsbNet::relayOurs(int shard)
{
    if (!relayAlive(shard))
        return false;
    QString c = readStatus(shard).value("config").toString();
    c.replace('\\', '/');
    return c.compare(relayCfgPath(), Qt::CaseInsensitive) == 0;
}

Outcome UsbNet::startRelay(int shard)
{
    if (relayOurs(shard))
        return {true, ""};
    // 5 máy cấp song song cùng gọi vào đây: không khoá thì mỗi luồng bật 1 relay và luồng sau tắt relay của luồng trước
    QMutexLocker startLock(&m_relayStartMtx);
    {
        QMutexLocker l(&m_mtx);
        m_stCache.remove(shard);
    }
    if (relayOurs(shard))
        return {true, ""};
    if (relayAlive(shard))
        m_log(QString("🌐 Relay %1 đang chạy là bản cũ / của tool khác (không có proxy của PhoneWall) → bật lại").arg(shard + 1));
    const QString script = dir() + "/usbnet_relay.py";
    if (!QFileInfo::exists(script))
        return {false, "thiếu file usbnet_relay.py cạnh PhoneWall.exe"};
    const QStringList py = pythonCmd();
    if (py.isEmpty())
        return {false, "không tìm thấy Python (cần để chạy relay). Cài Python hoặc đặt đường dẫn python.exe"};
    writeRelayCfg();
    const int a = kBasePort + shard * perRelay(), b = a + perRelay() - 1;
    const QString busy = freeRelayPorts(a, b);                   // relay cũ chạy ngầm giữ cổng → tắt trước
    if (!busy.isEmpty())
        return {false, QString("cổng %1 đang bị %2 chiếm — tắt chương trình đó rồi bấm lại").arg(a).arg(busy)};
    const QString logFile = QString("%1/usbnet_relay_%2.log").arg(dir()).arg(shard);
    const QString status = QString("%1/usbnet_status_%2.json").arg(dir()).arg(shard);
    QProcess p;
    p.setProgram(py.first());
    p.setArguments(py.mid(1) + QStringList{script, "--ports", QString("%1-%2").arg(a).arg(b), "--config",
                                           relayCfgPath(), "--status", status});
    p.setWorkingDirectory(dir());
    p.setStandardOutputFile(logFile, QIODevice::Append);
    p.setStandardErrorFile(logFile, QIODevice::Append);
    Adb::hideWindow(p);
    qint64 pid = 0;
    const double t0 = nowS();
    if (!p.startDetached(&pid))
        return {false, "không chạy được Python: " + py.join(' ')};
    {
        QMutexLocker l(&m_mtx);
        m_pids[shard] = pid;
        m_stCache.remove(shard);
    }
    for (int i = 0; i < 40; ++i) {
        sleepS(0.25);
        const QJsonObject st = readStatus(shard);
        if (!st.isEmpty() && st.value("time").toDouble() >= t0 - 0.5) {
            m_log(QString("🌐 Relay %1 đã bật (cổng %2-%3)").arg(shard + 1).arg(a).arg(b));
            return {true, ""};
        }
    }
    return {false, QString("relay không phản hồi (xem usbnet_relay_%1.log)").arg(shard)};
}

Outcome UsbNet::ensureRelays()
{
    QSet<int> shards;
    {
        QMutexLocker l(&m_mtx);
        for (const QJsonValue &v : m_state.value("slots").toObject())
            shards.insert(shardOfSlot(v.toInt()));
    }
    if (shards.isEmpty())
        shards.insert(0);
    QStringList errs;
    QList<int> sorted = shards.values();
    std::sort(sorted.begin(), sorted.end());
    for (int sh : sorted) {
        Outcome r = startRelay(sh);
        if (!r.first)
            errs << r.second;
    }
    return {errs.isEmpty(), errs.join("; ")};
}

int UsbNet::relaysRunning()
{
    QSet<int> shards;
    {
        QMutexLocker l(&m_mtx);
        for (const QJsonValue &v : m_state.value("slots").toObject())
            shards.insert(shardOfSlot(v.toInt()));
        for (int k : m_pids.keys())
            shards.insert(k);
    }
    int n = 0;
    for (int sh : shards)
        n += relayAlive(sh);
    return n;
}

void UsbNet::stopRelays()
{
    QSet<int> shards{0};
    {
        QMutexLocker l(&m_mtx);
        for (const QJsonValue &v : m_state.value("slots").toObject())
            shards.insert(shardOfSlot(v.toInt()));
        for (int k : m_pids.keys())
            shards.insert(k);
    }
    for (int sh : shards) {
        QSet<qint64> pids;
        {
            QMutexLocker l(&m_mtx);
            if (m_pids.contains(sh))
                pids.insert(m_pids.take(sh));
        }
        const QJsonObject st = readStatus(sh);
        if (!st.isEmpty() && st.value("pid").toDouble() > 0)
            pids.insert(qint64(st.value("pid").toDouble()));
        for (qint64 pid : pids) {
            // PID cũ trong file trạng thái có thể đã bị Windows cấp cho tiến trình khác (vd. adb server)
            // → chỉ tắt khi đúng là python, không thì tắt nhầm adb = mọi máy rớt.
            QProcess tl;
            Adb::hideWindow(tl);
            tl.start("tasklist", {"/FI", QString("PID eq %1").arg(pid), "/FO", "CSV", "/NH"});
            tl.waitForFinished(5000);
            const QString name = QString::fromLocal8Bit(tl.readAllStandardOutput()).section(',', 0, 0).remove('"').trimmed().toLower();
            if (!(name.startsWith("python") || name == "py.exe"))
                continue;
            QProcess k;
            Adb::hideWindow(k);
            k.start("taskkill", {"/PID", QString::number(pid), "/T", "/F"});
            k.waitForFinished(5000);
        }
        QFile::remove(QString("%1/usbnet_status_%2.json").arg(dir()).arg(sh));
        freeRelayPorts(kBasePort + sh * perRelay(), kBasePort + (sh + 1) * perRelay() - 1);          // relay cũ không còn trong danh sách vẫn bị tắt
    }
    {
        QMutexLocker l(&m_mtx);
        m_stCache.clear();
    }
    m_log("🌐 Đã tắt relay — các máy MẤT MẠNG USB");
}

QJsonObject UsbNet::portStatus(const QString &serial)
{
    int sl;
    {
        QMutexLocker l(&m_mtx);
        const QJsonObject slotMap = m_state.value("slots").toObject();
        if (!slotMap.contains(serial))
            return {};
        sl = slotMap.value(serial).toInt();
    }
    const QJsonObject st = readStatus(shardOfSlot(sl));
    if (st.isEmpty() || nowS() - st.value("time").toDouble() > 4)
        return {};
    return st.value("ports").toObject().value(QString::number(kBasePort + sl)).toObject();
}

// ---------------------------------------------------------------- trạng thái hiển thị
UsbNet::State UsbNet::deviceState(const QString &serial)
{
    {
        QMutexLocker l(&m_mtx);
        if (m_busy.contains(serial))
            return {"busy", "Đang cấp..."};
    }
    const bool want = wanted(serial);
    const QJsonObject st = portStatus(serial);
    const bool connected = st.value("connected").toBool();
    if (!want && !connected)
        return {"none", "—"};
    if (st.isEmpty())
        return {"relay_off", "Relay tắt"};
    if (!st.value("listening").toBool(true))
        return {"error", st.value("listen_err").toString("cổng bận")};
    if (!connected)
        return {"lost", "Mất kết nối"};
    const double lastErr = st.value("last_err").toDouble(), lastOk = st.value("last_ok").toDouble();
    if (lastErr > lastOk && nowS() - lastErr < 60)
        return {"error", "Lỗi: " + st.value("err").toString()};
    if (lastOk > 0 || st.value("dns_ok").toBool()) {
        QString pt;
        const QJsonValue pv = st.value("proxy");
        const bool hasProxy = !(pv.isNull() || pv.isUndefined() || (pv.isBool() && !pv.toBool()) ||
                                (pv.isString() && pv.toString().isEmpty()));
        if (hasProxy) {
            const QString t = st.value("ptype").toString();
            pt = t == "socks5" ? " · SOCKS5" : t == "socks4" ? " · SOCKS4" : t == "http" ? " · HTTP" : "";
        }
        if (!hasProxy && !proxyRaw(serial).isEmpty())
            return {"error", "Đã cấp ⚠ CHƯA qua proxy (bấm Cấp lại)"};
        return {"ok", "Đã cấp" + pt};
    }
    return {"wait", "Đã cấp (chờ truy cập)"};
}

QString UsbNet::traffic(const QString &serial)
{
    const QJsonObject st = portStatus(serial);
    if (st.isEmpty())
        return {};
    auto f = [](double n) {
        return n >= 1048576 ? QString("%1MB").arg(n / 1048576.0, 0, 'f', 1) : QString("%1KB").arg(qint64(n) / 1024);
    };
    return QString("↓%1 ↑%2 · %3 kết nối").arg(f(st.value("down").toDouble()), f(st.value("up").toDouble()))
        .arg(st.value("conns").toInt());
}

QString UsbNet::model(const QString &serial)
{
    {
        QMutexLocker l(&m_mtx);
        if (m_models.contains(serial))
            return m_models.value(serial);
    }
    const QString m = Adb::shell(serial, "getprop ro.product.model", 8000).section('\n', 0, 0).trimmed();
    QMutexLocker l(&m_mtx);
    m_models[serial] = m;
    return m;
}

// ---------------------------------------------------------------- cấp / ngắt
Outcome UsbNet::waitOnline(const QString &serial, const LogFn &step, int tries)
{
    QString last;
    for (int i = 0; i < tries; ++i) {
        Adb::Result r = Adb::run(serial, {"get-state"}, 10000);
        last = r.text();
        if (r.code == 0 && last.endsWith("device"))
            return {true, ""};
        step(QString("máy chưa sẵn sàng (%1) → kết nối lại (%2/%3)").arg(last.right(40).isEmpty() ? "?" : last.right(40)).arg(i + 1).arg(tries));
        if (last.contains("unauthorized"))
            return {false, "máy chưa cho phép gỡ lỗi USB → bấm 'Cho phép' trên màn hình máy"};
        Adb::run(serial, {"reconnect"}, 10000);
        sleepS(3);
        Adb::run(serial, {"wait-for-device"}, 15000);
    }
    if (last.contains("not found"))
        return {false, "PC không thấy máy (cáp lỏng / hub thiếu nguồn) → rút cắm lại cáp rồi Cấp lại"};
    return {false, "máy offline (" + last.right(60) + ") → rút cắm lại cáp rồi Cấp lại"};
}

Outcome UsbNet::ensureApk(const LogFn &step)
{
    const QString apk = dir() + "/gnirehtet.apk";
    if (QFileInfo(apk).size() > 10000)
        return {true, ""};
    QMutexLocker l(&m_apkMtx);                               // nhiều máy cùng cấp → chỉ tải 1 lần
    if (QFileInfo(apk).size() > 10000)
        return {true, ""};
    step("tải app gnirehtet.apk từ GitHub (chỉ lần đầu)");
    QString dest = QDir::toNativeSeparators(apk);
    dest.replace("'", "''");
    const QString ps = QString(
        "$ErrorActionPreference='Stop'; [Net.ServicePointManager]::SecurityProtocol='Tls12';"
        "$z=Join-Path $env:TEMP 'pw_gnirehtet.zip'; $d=Join-Path $env:TEMP 'pw_gnirehtet';"
        "Invoke-WebRequest -UseBasicParsing '%1' -OutFile $z;"
        "if(Test-Path $d){Remove-Item $d -Recurse -Force}; Expand-Archive $z $d;"
        "$a=Get-ChildItem $d -Recurse -Filter gnirehtet.apk | Select-Object -First 1; Copy-Item $a.FullName '%2' -Force")
        .arg(kApkUrl, dest);
    QProcess p;
    Adb::hideWindow(p);
    p.start("powershell", {"-NoProfile", "-ExecutionPolicy", "Bypass", "-Command", ps});
    p.waitForFinished(180000);
    if (QFileInfo(apk).size() > 10000)
        return {true, ""};
    return {false, QString("không tự tải được gnirehtet.apk. Tải tay: %1 → giải nén → chép gnirehtet.apk vào %2")
                       .arg(kApkUrl, QDir::toNativeSeparators(dir()))};
}

Outcome UsbNet::installApp(const QString &serial, const LogFn &step)
{
    Outcome r = ensureApk(step);
    if (!r.first)
        return r;
    const QString apk = QDir::toNativeSeparators(dir() + "/gnirehtet.apk");
    QString out;
    for (int attempt = 0; attempt < 3; ++attempt) {
        step(QString("cài app VPN (gnirehtet)") + (attempt ? QString(" — thử lại %1").arg(attempt + 1) : QString()));
        out = Adb::run(serial, {"install", "-r", "-g", apk}, 180000).text();
        if (out.contains("Success"))
            return {true, ""};
        if (out.contains("Unknown option") || out.contains("-g")) {
            out = Adb::run(serial, {"install", "-r", apk}, 180000).text();
            if (out.contains("Success"))
                return {true, ""};
        }
        // cách 2: chép lên máy rồi cài bằng pm (né lỗi 'adb install' trên một số máy)
        const QString tmp = "/data/local/tmp/pw_gnirehtet.apk";
        if (Adb::run(serial, {"push", apk, tmp}, 120000).code == 0) {
            const QString out2 = Adb::shell(serial, QString("pm install -r -g %1 || pm install -r %1; rm -f %1").arg(tmp), 120000);
            if (out2.contains("Success"))
                return {true, ""};
            if (!out2.isEmpty())
                out = out2;
        }
        if (QRegularExpression("offline|not found|no devices|device still authorizing|closed",
                               QRegularExpression::CaseInsensitiveOption).match(out).hasMatch()) {
            Outcome w = waitOnline(serial, step);
            if (!w.first)
                return w;
            continue;
        }
        break;
    }
    if (out.contains("INSTALL_FAILED_USER_RESTRICTED"))
        return {false, "máy chặn cài qua USB (Xiaomi/Oppo: bật 'Cài đặt qua USB' trong Tùy chọn nhà phát triển)"};
    if (out.contains("INSTALL_FAILED_INSUFFICIENT_STORAGE"))
        return {false, "máy hết bộ nhớ"};
    return {false, "cài app lỗi: " + out.right(150)};
}

bool UsbNet::acceptVpnDialog(const QString &serial)
{
    Tools::UiAuto ui(serial);
    try {
        ui.dump();
    } catch (...) {
        return false;
    }
    for (const Tools::UiNode &n : ui.nodes())
        if (n.a.value("package") == "com.android.vpndialogs" && n.rid() == "android:id/button1") {
            ui.tap(n);
            return true;
        }
    return false;
}

Outcome UsbNet::connect(const QString &serial, bool autoVpn, bool testAfter, const LogFn &step)
{
    {
        QMutexLocker l(&m_mtx);
        if (m_busy.contains(serial))
            return {false, "đang cấp rồi"};
        m_busy.insert(serial);
    }
    auto done = [&](Outcome r) {
        QMutexLocker l(&m_mtx);
        m_busy.remove(serial);
        m_lastTry[serial] = nowS();
        return r;
    };
    Outcome r = waitOnline(serial, step);
    if (!r.first)
        return done(r);
    if (!Adb::shell(serial, QString("pm list packages %1").arg(kAppPkg), 15000).contains(kAppPkg)) {
        r = installApp(serial, step);
        if (!r.first)
            return done(r);
    }
    const int sl = slot(serial), port = kBasePort + sl;
    writeRelayCfg();
    r = startRelay(shardOfSlot(sl));
    if (!r.first)
        return done(r);
    QJsonObject st = portStatus(serial);
    if (!st.isEmpty() && !st.value("listening").toBool(true))
        return done({false, st.value("listen_err").toString("cổng bận")});
    step(QString("nối cổng %1").arg(port));
    Adb::run(serial, {"reverse", "--remove", "localabstract:gnirehtet"}, 10000);
    Adb::Result rr = Adb::run(serial, {"reverse", "localabstract:gnirehtet", QString("tcp:%1").arg(port)}, 15000);
    if (rr.code != 0)
        return done({false, "adb reverse lỗi: " + rr.text().left(100)});
    {
        QMutexLocker l(&m_mtx);
        QJsonArray w = m_state.value("wanted").toArray();
        if (!w.contains(serial)) {
            w.append(serial);
            m_state["wanted"] = w;
            save();
        }
    }
    step("bật VPN trên máy");
    Adb::shell(serial, "input keyevent 224");
    // app còn phiên cũ (relay cũ đã bị tắt) thì START không làm gì, app tự thử lại rất chậm → tắt hẳn rồi bật lại
    const QString startCmd = QString("am start -a %1.START -n %2 --esa dnsServers %3 --esa routes 0.0.0.0/0")
                                 .arg(kAppPkg, kAppActivity, kDns);
    Adb::shell(serial, QString("am start -a %1.STOP -n %2").arg(kAppPkg, kAppActivity), 15000);
    sleepS(1.5);
    Adb::shell(serial, startCmd, 20000);
    const double t0 = nowS(), tEnd = t0 + 30;
    bool tapped = false, ok = false, restarted = false;
    while (nowS() < tEnd) {
        if (portStatus(serial).value("connected").toBool()) {
            ok = true;
            break;
        }
        if (!restarted && nowS() - t0 > 14) {                // chưa nối → tắt app hẳn, bật lại 1 lần
            restarted = true;
            step("chưa nối → khởi động lại app gnirehtet");
            Adb::shell(serial, QString("am force-stop %1").arg(kAppPkg), 15000);
            sleepS(1.0);
            Adb::shell(serial, startCmd, 20000);
            continue;
        }
        if (autoVpn && !tapped && acceptVpnDialog(serial)) {
            step("đã bấm OK cho phép VPN");
            tapped = true;
            continue;
        }
        sleepS(0.8);
    }
    if (!ok)
        return done({false, "app chưa nối được relay (máy có hỏi cho phép VPN không? bật 'Tự đồng ý VPN')"});
    if (!testAfter)
        return done({true, "đã cấp mạng"});
    step("kiểm tra mạng");
    Outcome t = testNet(serial);
    return done({t.first, (t.first ? "có mạng · " : "đã cấp mạng, nhưng ") + t.second});
}

// Máy đã cấp rồi mà relay báo mất kết nối (thường do adb server khởi động lại → mất reverse):
// chỉ cần đặt lại adb reverse, app VPN trên máy tự nối lại. Không cài lại / không bật lại VPN.
Outcome UsbNet::quickRestore(const QString &serial)
{
    if (!wanted(serial))
        return {false, "máy chưa cấp"};
    {
        QMutexLocker l(&m_mtx);
        if (m_busy.contains(serial))
            return {false, "đang cấp rồi"};
        m_busy.insert(serial);
    }
    auto done = [&](Outcome r) {
        QMutexLocker l(&m_mtx);
        m_busy.remove(serial);
        return r;
    };
    const int port = kBasePort + slot(serial);
    Adb::Result rr = Adb::run(serial, {"reverse", "localabstract:gnirehtet", QString("tcp:%1").arg(port)}, 15000);
    if (rr.code != 0)
        return done({false, "adb reverse lỗi: " + rr.text().left(100)});
    const double tEnd = nowS() + 10;
    while (nowS() < tEnd) {
        if (portStatus(serial).value("connected").toBool())
            return done({true, QString("đã nối lại (adb reverse cổng %1)").arg(port)});
        sleepS(0.8);
    }
    return done({false, "adb reverse xong nhưng app chưa nối lại relay"});
}

Outcome UsbNet::disconnect(const QString &serial)
{
    {
        QMutexLocker l(&m_mtx);
        QJsonArray w = m_state.value("wanted").toArray();
        for (int i = w.size() - 1; i >= 0; --i)
            if (w[i].toString() == serial)
                w.removeAt(i);
        m_state["wanted"] = w;
        save();
    }
    Adb::shell(serial, QString("am start -a %1.STOP -n %2").arg(kAppPkg, kAppActivity), 15000);
    Adb::run(serial, {"reverse", "--remove", "localabstract:gnirehtet"}, 10000);
    return {true, "đã ngắt mạng USB"};
}

// Kết nối của app/game bị lỗi trong 10 phút gần nhất (relay ghi lại): TCP bị proxy từ chối / hết giờ, UDP bị chặn.
QString UsbNet::connIssues(const QString &serial)
{
    const QJsonObject st = portStatus(serial);
    QStringList parts;
    const QJsonArray fails = st.value("fails").toArray();
    if (!fails.isEmpty()) {
        QStringList f;
        for (const QJsonValue &v : fails) {
            const QJsonArray a = v.toArray();
            if (f.size() < 4)
                f << QString("%1 ×%2: %3").arg(a.at(0).toString()).arg(a.at(1).toInt()).arg(a.at(2).toString());
        }
        parts << QString("⚠ %1 đích TCP lỗi (%2)").arg(fails.size()).arg(f.join("; "));
    }
    const QJsonArray udp = st.value("udp_blocked").toArray();
    {
        QStringList u;
        for (const QJsonValue &v : udp) {
            const QJsonArray a = v.toArray();
            if (a.at(0).toString().endsWith(":123"))     // NTP (đồng bộ giờ của Android) — không liên quan game
                continue;
            if (u.size() < 4)
                u << QString("%1 ×%2").arg(a.at(0).toString()).arg(a.at(1).toInt());
        }
        if (!u.isEmpty())
            parts << QString("⚠ app gửi UDP bị chặn vì có proxy (%1) → game cần UDP thì proxy HTTP không chạy được").arg(u.join("; "));
    }
    QStringList ok;
    for (const QJsonValue &v : st.value("ok_ports").toArray())
        ok << QString::number(v.toInt());
    if (!ok.isEmpty() && !parts.isEmpty())
        parts << "cổng nối được: " + ok.join(",");
    return parts.join(" · ");
}

Outcome UsbNet::testNet(const QString &serial)
{
    const qint64 t0 = QDateTime::currentMSecsSinceEpoch();
    const QString out = Adb::shell(serial, "printf 'HEAD / HTTP/1.0\\r\\nHost: www.google.com\\r\\n\\r\\n' | "
                                           "(toybox nc -w 6 www.google.com 80 || nc -w 6 www.google.com 80) 2>&1 | head -1", 20000);
    const int ms = int(QDateTime::currentMSecsSinceEpoch() - t0);
    if (out.contains("HTTP/")) {
        // IP mà web thấy từ chính điện thoại → biết chắc máy có đi qua proxy hay không
        const QString ipOut = Adb::shell(serial, "printf 'GET / HTTP/1.0\\r\\nHost: api.ipify.org\\r\\n\\r\\n' | "
                                                 "(toybox nc -w 8 api.ipify.org 80 || nc -w 8 api.ipify.org 80) 2>&1 | tail -1", 20000);
        const QString ip = QRegularExpression("\\d+\\.\\d+\\.\\d+\\.\\d+").match(ipOut).captured(0);
        const QJsonObject st = portStatus(serial);
        const QJsonValue pv = st.value("proxy");
        const bool relayHasProxy = pv.isBool() ? pv.toBool() : !(pv.isNull() || pv.isUndefined());
        QString extra = ip.isEmpty() ? QString(" · IP máy: ?") : " · IP máy: " + ip;
        auto want = Tools::parseProxy(proxyRaw(serial));
        if (want && !relayHasProxy)
            extra += " ⚠ relay CHƯA nhận proxy (đi thẳng mạng PC)";
        else if (!want)
            extra += " (không proxy)";
        const QString iss = connIssues(serial);
        if (!iss.isEmpty())
            extra += " · " + iss;
        else
            extra += " · không có kết nối lỗi trong 10 phút";
        return {true, QString("%1ms").arg(ms) + extra};
    }
    const QString out2 = Adb::shell(serial, "ping -c 1 -W 3 www.google.com 2>&1 | head -1", 15000);
    const QJsonObject st = portStatus(serial);
    const QString err = st.value("err").toString();
    if (QRegularExpression("\\(\\d+\\.\\d+\\.\\d+\\.\\d+\\)").match(out2).hasMatch()) {
        if (st.value("last_ok").toDouble() > nowS() - 60)
            return {true, "DNS + web OK"};
        if (out.toLower().contains("not found") || out.isEmpty())
            return {true, "DNS OK (máy không có lệnh nc để thử web)"};
        return {false, "web không vào được" + (err.isEmpty() ? QString() : ": " + err)};
    }
    return {false, "chưa có mạng" + (err.isEmpty() ? QString() : " — " + err)};
}

QStringList UsbNet::needReconnect(const QSet<QString> &online)
{
    QStringList out;
    const double now = nowS();
    for (const QString &s : wantedList()) {
        bool busy;
        {
            QMutexLocker l(&m_mtx);
            busy = m_busy.contains(s);
        }
        if (!online.contains(s) || busy) {
            QMutexLocker l(&m_mtx);
            m_lostSince.remove(s);
            continue;
        }
        if (portStatus(s).value("connected").toBool()) {
            QMutexLocker l(&m_mtx);
            m_lostSince.remove(s);
            continue;
        }
        QMutexLocker l(&m_mtx);
        if (!m_lostSince.contains(s))
            m_lostSince[s] = now;
        if (now - m_lostSince.value(s) > 15 && now - m_lastTry.value(s, 0) > 60)
            out << s;
    }
    return out;
}
