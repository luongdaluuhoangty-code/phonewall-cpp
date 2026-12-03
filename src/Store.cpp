#include "Store.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMutex>
#include <QSaveFile>

namespace {
QMutex g_mtx;
QJsonObject g_data;
QDateTime g_mtime;
QDateTime g_seen;

QJsonObject loadNames()
{
    QFileInfo fi(Names::file());
    QDateTime mt = fi.exists() ? fi.lastModified() : QDateTime();
    if (!g_data.isEmpty() && mt == g_mtime)
        return g_data;
    QJsonObject d;
    QFile f(Names::file());
    if (f.open(QIODevice::ReadOnly))
        d = QJsonDocument::fromJson(f.readAll()).object();
    if (!d.contains("names"))
        d["names"] = QJsonObject();
    if (!d.contains("aliases"))
        d["aliases"] = QJsonObject();
    g_data = d;
    g_mtime = mt;
    return d;
}

QString keyOf(const QJsonObject &d, const QString &serial)
{
    return d.value("aliases").toObject().value(serial).toString(serial);   // serial phần cứng nếu đã biết
}
} // namespace

namespace Names {

QString file()
{
    QString dir = qEnvironmentVariable("TOOLCLICK_SHARED_DIR");
    if (dir.isEmpty())
        dir = QDir::homePath() + "/toolclick_shared";
    QDir().mkpath(dir);
    return dir + "/device_names.json";
}

QString get(const QString &serial)
{
    QMutexLocker l(&g_mtx);
    const QJsonObject d = loadNames();
    const QJsonObject names = d.value("names").toObject();
    QString n = names.value(keyOf(d, serial)).toString();
    if (n.isEmpty())
        n = names.value(serial).toString();
    return n;
}

QString key(const QString &serial)
{
    QMutexLocker l(&g_mtx);
    return keyOf(loadNames(), serial);
}

void setAlias(const QString &serial, const QString &key)
{
    if (serial.isEmpty() || key.isEmpty() || serial == key)
        return;
    QMutexLocker l(&g_mtx);
    g_data = QJsonObject();
    QJsonObject d = loadNames();
    QJsonObject al = d.value("aliases").toObject();
    if (al.value(serial).toString() == key)
        return;
    al[serial] = key;
    d["aliases"] = al;
    d["updated"] = double(QDateTime::currentMSecsSinceEpoch()) / 1000.0;
    QSaveFile f(file());
    if (f.open(QIODevice::WriteOnly)) {
        f.write(QJsonDocument(d).toJson(QJsonDocument::Indented));
        f.commit();
    }
    g_data = QJsonObject();
}

void set(const QString &serial, const QString &name)
{
    QMutexLocker l(&g_mtx);
    g_data = QJsonObject();
    QJsonObject d = loadNames();                        // đọc mới nhất → không đè thay đổi của tool khác
    QJsonObject names = d.value("names").toObject();
    const QString key = keyOf(d, serial);
    if (name.trimmed().isEmpty())
        names.remove(key);
    else
        names[key] = name.trimmed();
    if (key != serial)
        names.remove(serial);
    d["names"] = names;
    d["updated"] = double(QDateTime::currentMSecsSinceEpoch()) / 1000.0;
    QSaveFile f(file());
    if (f.open(QIODevice::WriteOnly)) {
        f.write(QJsonDocument(d).toJson(QJsonDocument::Indented));
        f.commit();
    }
    g_data = QJsonObject();
}

QString findDuplicate(const QString &name, const QString &exceptSerial)
{
    QMutexLocker l(&g_mtx);
    const QJsonObject d = loadNames();
    const QString skip = keyOf(d, exceptSerial);
    const QJsonObject names = d.value("names").toObject();
    for (auto it = names.begin(); it != names.end(); ++it)
        if (it.key() != skip && it.value().toString().trimmed().compare(name.trimmed(), Qt::CaseInsensitive) == 0)
            return it.key();
    return {};
}

bool changedSinceLastCheck()
{
    QFileInfo fi(file());
    QDateTime mt = fi.exists() ? fi.lastModified() : QDateTime();
    if (mt == g_seen)
        return false;
    g_seen = mt;
    return true;
}

} // namespace Names

namespace Groups {

static QString path() { return QCoreApplication::applicationDirPath() + "/groups.json"; }

List load()
{
    List out;
    QFile f(path());
    if (!f.open(QIODevice::ReadOnly))
        return out;
    const QByteArray raw = f.readAll();
    // giữ đúng thứ tự nhóm như trong file (QJsonObject tự sắp xếp nên đọc thứ tự khoá thủ công)
    const QJsonObject o = QJsonDocument::fromJson(raw).object();
    QStringList order;
    int pos = 0;
    while ((pos = raw.indexOf('"', pos)) >= 0) {
        int end = raw.indexOf('"', pos + 1);
        if (end < 0)
            break;
        const QString k = QString::fromUtf8(raw.mid(pos + 1, end - pos - 1));
        int after = end + 1;
        while (after < raw.size() && (raw[after] == ' ' || raw[after] == '\n' || raw[after] == '\r' || raw[after] == '\t'))
            ++after;
        if (after < raw.size() && raw[after] == ':' && o.contains(k) && !order.contains(k))
            order << k;
        pos = end + 1;
    }
    for (const QString &k : order) {
        QStringList members;
        for (const auto &v : o.value(k).toArray())
            members << v.toString();
        out.append({k, members});
    }
    return out;
}

void save(const List &groups)
{
    // tự ghi JSON để giữ thứ tự nhóm
    QByteArray out = "{\n";
    for (int i = 0; i < groups.size(); ++i) {
        QJsonArray arr;
        for (const QString &s : groups[i].second)
            arr.append(s);
        QByteArray key = QJsonDocument(QJsonArray{groups[i].first}).toJson(QJsonDocument::Compact);
        key = key.mid(1, key.size() - 2);                // "tên"
        out += "  " + key + ": " + QJsonDocument(arr).toJson(QJsonDocument::Compact);
        out += (i + 1 < groups.size()) ? ",\n" : "\n";
    }
    out += "}\n";
    QSaveFile f(path());
    if (f.open(QIODevice::WriteOnly)) {
        f.write(out);
        f.commit();
    }
}

} // namespace Groups
