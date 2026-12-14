#include "Tools.h"
#include "Adb.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QDirIterator>
#include <QFile>
#include <QFileInfo>
#include <QHash>
#include <QStorageInfo>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMutex>
#include <QProcess>
#include <QRegularExpression>
#include <QSaveFile>
#include <QTemporaryDir>
#include <QThread>
#include <QUrl>
#include <QXmlStreamReader>

#include <cstring>
#include <memory>
#include <stdexcept>

namespace {

void sleepS(double s) { QThread::msleep(static_cast<unsigned long>(s * 1000)); }
double nowS() { return QDateTime::currentMSecsSinceEpoch() / 1000.0; }
std::runtime_error fail(const QString &m) { return std::runtime_error(m.toStdString()); }

const QList<QPair<QString, QString>> kInstallErrors = {
    {"INSTALL_FAILED_UPDATE_INCOMPATIBLE", "app cũ trên máy khác chữ ký → gỡ app cũ rồi cài lại"},
    {"INSTALL_FAILED_VERSION_DOWNGRADE", "máy đang có bản mới hơn → gỡ app cũ rồi cài lại"},
    {"INSTALL_FAILED_INSUFFICIENT_STORAGE", "máy hết bộ nhớ"},
    {"INSTALL_FAILED_USER_RESTRICTED", "máy chặn cài qua USB (Xiaomi/Oppo: bật 'Cài đặt qua USB' trong Tùy chọn nhà phát triển)"},
    {"INSTALL_FAILED_NO_MATCHING_ABIS", "APK không hợp CPU của máy (tải bản arm64/armeabi phù hợp)"},
    {"INSTALL_FAILED_OLDER_SDK", "Android của máy quá cũ so với app"},
    {"INSTALL_FAILED_ALREADY_EXISTS", "app đã có"},
    {"INSTALL_FAILED_INVALID_APK", "file APK hỏng"},
    {"INSTALL_PARSE_FAILED", "file APK hỏng / không đọc được"},
    {"INSTALL_FAILED_VERIFICATION_FAILURE", "máy chặn xác minh (tắt 'Xác minh ứng dụng qua USB')"},
    {"INSTALL_FAILED_ABORTED", "người dùng / máy huỷ cài (xem màn hình máy có hỏi xác nhận không)"},
    {"INSTALL_FAILED_MISSING_SPLIT", "thiếu file split APK (dùng .xapk / .apks đầy đủ)"},
};

QString explainInstall(const QString &out)
{
    QRegularExpressionMatch m = QRegularExpression("(INSTALL_[A-Z_]+)").match(out);
    if (m.hasMatch()) {
        const QString code = m.captured(1);
        for (const auto &e : kInstallErrors)
            if (code.startsWith(e.first))
                return QString("%1 [%2]").arg(e.second, code);
        return code;
    }
    QStringList lines = out.split('\n', Qt::SkipEmptyParts);
    return lines.isEmpty() ? QString("lỗi không rõ") : lines.last().trimmed().left(150);
}

bool isAscii(const QString &s)
{
    for (QChar c : s)
        if (c.unicode() >= 128)
            return false;
    return true;
}

// khoá theo file: chép / giải nén 1 LẦN rồi dùng chung cho mọi máy (file 1GB × 30 máy không chép 30 lần)
QString fileKey(const QString &path)
{
    const QFileInfo fi(path);
    return fi.absoluteFilePath() + "|" + QString::number(fi.size()) + "|" + QString::number(fi.lastModified().toMSecsSinceEpoch());
}

QString asciiPath(const QString &path, const QString &, int)
{
    if (isAscii(path))
        return path;
    static QMutex m;
    static QHash<QString, QString> cache;
    static QTemporaryDir dir(QDir::tempPath() + "/pw_ascii_XXXXXX");
    QMutexLocker l(&m);                                  // máy khác đợi máy đầu chép xong
    const QString key = fileKey(path);
    if (cache.contains(key) && QFileInfo::exists(cache[key]))
        return cache[key];
    const QString ext = QFileInfo(path).suffix().toLower();
    const QString dst = QString("%1/pw_%2.%3").arg(dir.path()).arg(cache.size()).arg(ext.isEmpty() ? "apk" : ext);
    QFile::remove(dst);
    if (!QFile::copy(path, dst))
        return path;
    cache[key] = dst;
    return dst;
}

qint64 sizeOf(const QString &path)
{
    const QFileInfo fi(path);
    if (fi.isFile())
        return fi.size();
    qint64 n = 0;
    QDirIterator it(path, QDir::Files, QDirIterator::Subdirectories);
    while (it.hasNext()) {
        it.next();
        n += it.fileInfo().size();
    }
    return n;
}

// dung lượng trống của máy (byte), -1 nếu không đọc được
qint64 phoneFree(const QString &serial, const QString &mount)
{
    const QStringList lines = Adb::shell(serial, "df -k " + mount, 10000).split('\n', Qt::SkipEmptyParts);
    for (int i = lines.size() - 1; i >= 1; --i) {
        const QStringList c = lines[i].simplified().split(' ');
        if (c.size() >= 4) {
            bool ok = false;
            const qint64 kb = c[3].toLongLong(&ok);   // cột Available
            if (ok)
                return kb * 1024;
        }
    }
    return -1;
}

QString gb(qint64 n) { return QString("%1 GB").arg(n / 1073741824.0, 0, 'f', 2); }

QStringList deviceAbis(const QString &serial)
{
    QString out = Adb::shell(serial, "getprop ro.product.cpu.abilist");
    if (out.isEmpty())
        out = Adb::shell(serial, "getprop ro.product.cpu.abi");
    QStringList abis;
    for (const QString &a : out.split(',', Qt::SkipEmptyParts))
        abis << a.trimmed().replace('-', '_');
    return abis;
}

QStringList filterAbiSplits(const QString &serial, const QStringList &apks)
{
    const QStringList abis = deviceAbis(serial);
    static const QStringList all = {"arm64_v8a", "armeabi_v7a", "armeabi", "x86_64", "x86", "mips"};
    auto abiOf = [](const QString &p) -> QString {
        const QString name = QFileInfo(p).fileName().toLower();
        for (const QString &a : all)
            if (name.endsWith("." + a + ".apk") || name == a + ".apk")
                return a;
        return {};
    };
    QStringList keep;
    for (const QString &p : apks) {
        const QString a = abiOf(p);
        if (a.isEmpty() || abis.isEmpty() || abis.contains(a))
            keep << p;
    }
    return keep.isEmpty() ? apks : keep;
}

Outcome installFiles(const QString &serial, QStringList files)
{
    QTemporaryDir tmp(QDir::tempPath() + "/pw_apk_XXXXXX");
    for (int i = 0; i < files.size(); ++i)
        files[i] = QDir::toNativeSeparators(asciiPath(files[i], tmp.path(), i));
    const QString verb = files.size() > 1 ? "install-multiple" : "install";
    qint64 total = 0;
    for (const QString &f : files)
        total += sizeOf(f);
    // Android cần chỗ ~2 lần file (bản tạm + bản cài) + dư 300MB
    const qint64 need = total * 2 + 300LL * 1048576, freeB = phoneFree(serial, "/data");
    if (freeB >= 0 && freeB < need)
        return {false, QString("máy thiếu dung lượng: file %1, cần trống ~%2, máy còn %3 → xoá bớt app/ảnh/video")
                           .arg(gb(total), gb(need), gb(freeB))};
    // file càng to chờ càng lâu: 15 phút + 1 giây mỗi MB (cáp/hub chậm vẫn đủ)
    const int timeoutMs = int(std::min<qint64>(900000 + total / 1048576 * 1000, 3 * 3600 * 1000));
    QString out;
    const QList<QStringList> flagSets = {{"-r", "-d", "-g"}, {"-r", "-d"}, {"-r"}};   // máy cũ không hiểu -g / -d
    for (const QStringList &flags : flagSets) {
        Adb::Result r = Adb::run(serial, QStringList{verb} + flags + files, timeoutMs);
        out = r.text();
        if (r.err == "hết thời gian chờ")
            return {false, QString("hết thời gian chờ (%1 phút) khi cài file %2 → cáp/hub USB chậm; cài ít máy một lúc").arg(timeoutMs / 60000).arg(gb(total))};
        if (out.contains("Success"))
            return {true, "cài xong"};
        if (!QRegularExpression("Unknown option|unrecognized|-g|-d").match(out).hasMatch())
            break;
    }
    QString msg = explainInstall(out);
    // khác chữ ký: ghi kèm tên gói để PhoneWall hỏi "gỡ bản cũ rồi cài lại" cho các máy này
    if (out.contains("INSTALL_FAILED_UPDATE_INCOMPATIBLE") || out.contains("INSTALL_FAILED_VERSION_DOWNGRADE")) {
        QRegularExpressionMatch m = QRegularExpression("Package ([A-Za-z0-9_.]+)").match(out);
        if (m.hasMatch())
            msg += " {pkg=" + m.captured(1) + "}";
    }
    return {false, msg};
}

QString humanSize(qint64 n)
{
    return n >= 1048576 ? QString("%1 MB").arg(n / 1048576.0, 0, 'f', 1) : QString("%1 KB").arg(std::max<qint64>(1, n / 1024));
}

} // namespace

namespace Tools {

const QStringList kApkExts = {".apk", ".xapk", ".apks", ".apkm"};

bool isApk(const QString &path)
{
    const QString l = path.toLower();
    for (const QString &e : kApkExts)
        if (l.endsWith(e))
            return QFileInfo(path).isFile();
    return false;
}

QString shQuote(const QString &s)
{
    QString r = s;
    r.replace("'", "'\"'\"'");
    return "'" + r + "'";
}

Outcome installSplit(const QString &serial, const QStringList &apks)
{
    return installFiles(serial, filterAbiSplits(serial, apks));
}

Outcome installPackage(const QString &serial, const QString &path)
{
    if (path.toLower().endsWith(".apk"))
        return installFiles(serial, {path});
    // .xapk / .apks / .apkm = file zip chứa nhiều apk (+ OBB): giải nén bằng tar có sẵn trong Windows 10+
    // giải nén 1 LẦN, mọi máy dùng chung (gói 1GB không giải nén lại cho từng máy)
    static QMutex bundleMtx;
    static QHash<QString, std::shared_ptr<QTemporaryDir>> bundles;
    std::shared_ptr<QTemporaryDir> tmpPtr;
    {
        QMutexLocker l(&bundleMtx);
        const QString key = fileKey(path);
        tmpPtr = bundles.value(key);
        if (!tmpPtr || !QFileInfo::exists(tmpPtr->path())) {
            for (auto it = bundles.begin(); it != bundles.end();)        // gói cũ → xoá cho đỡ đầy ổ C
                it = it.value().use_count() == 1 ? bundles.erase(it) : std::next(it);
            const qint64 pcFree = QStorageInfo(QDir::tempPath()).bytesAvailable();
            const qint64 pkg = QFileInfo(path).size();
            if (pcFree > 0 && pcFree < pkg * 2 + 500LL * 1048576)
                return {false, QString("ổ đĩa PC (thư mục Temp) thiếu chỗ giải nén: gói %1, ổ còn %2").arg(gb(pkg), gb(pcFree))};
            tmpPtr = std::make_shared<QTemporaryDir>(QDir::tempPath() + "/pw_bundle_XXXXXX");
            QProcess p;
            Adb::hideWindow(p);
            p.start("tar", {"-xf", QDir::toNativeSeparators(path), "-C", QDir::toNativeSeparators(tmpPtr->path())});
            if (!p.waitForStarted(5000) || !p.waitForFinished(1800000) || p.exitCode() != 0)
                return {false, "không giải nén được gói (file hỏng / mã hoá?) " + QString::fromLocal8Bit(p.readAllStandardError()).trimmed().left(100)};
            bundles[key] = tmpPtr;
        }
    }
    QTemporaryDir &tmp = *tmpPtr;
    QStringList apks, obbDirs;
    QDirIterator it(tmp.path(), QDir::Files | QDir::Dirs | QDir::NoDotAndDotDot, QDirIterator::Subdirectories);
    while (it.hasNext()) {
        const QString f = it.next();
        const QString rel = QDir(tmp.path()).relativeFilePath(f);
        const QFileInfo fi(f);
        if (fi.isDir()) {
            if (rel.toLower().startsWith("android/obb/") && rel.count('/') == 2)
                obbDirs << f;
        } else if (f.toLower().endsWith(".apk") && !rel.toLower().contains("android/obb")) {
            apks << f;
        }
    }
    if (apks.isEmpty())
        return {false, "trong gói không có file .apk"};
    apks = filterAbiSplits(serial, apks);
    qint64 obbSize = 0;
    for (const QString &d : obbDirs)
        obbSize += sizeOf(d);
    if (obbSize > 0) {
        qint64 apkSize = 0;
        for (const QString &a : apks)
            apkSize += sizeOf(a);
        const qint64 need = apkSize * 2 + obbSize + 400LL * 1048576, freeB = phoneFree(serial, "/data");
        if (freeB >= 0 && freeB < need)
            return {false, QString("máy thiếu dung lượng: app + dữ liệu OBB cần trống ~%1, máy còn %2 → xoá bớt").arg(gb(need), gb(freeB))};
    }
    Outcome res = installFiles(serial, apks);
    if (res.first && !obbDirs.isEmpty()) {
        Adb::shell(serial, "mkdir -p /sdcard/Android/obb");
        for (const QString &d : obbDirs) {
            Adb::Result r = Adb::run(serial, {"push", QDir::toNativeSeparators(d), "/sdcard/Android/obb/"}, 3600000);
            if (r.code != 0)
                return {false, "đã cài app nhưng chép OBB lỗi: " + r.text().left(120)};
        }
        res.second += QString(" + chép %1 thư mục OBB").arg(obbDirs.size());
    }
    if (res.first && apks.size() > 1)
        res.second += QString(" (%1 file apk)").arg(apks.size());
    return res;
}

Outcome pushPath(const QString &serial, const QString &local, QString remoteDir)
{
    if (!remoteDir.endsWith('/'))
        remoteDir += '/';
    Adb::shell(serial, "mkdir -p " + shQuote(remoteDir));
    Adb::Result r = Adb::run(serial, {"push", QDir::toNativeSeparators(local), remoteDir}, 3600000);
    const QString out = r.text();
    if (r.code != 0) {
        QStringList lines = out.split('\n', Qt::SkipEmptyParts);
        return {false, lines.isEmpty() ? QString("lỗi push") : lines.last().trimmed().left(150)};
    }
    QString name = QFileInfo(QDir::cleanPath(local)).fileName();
    const QString remote = remoteDir + name;
    if (QFileInfo(local).isFile()) {                     // báo cho Thư viện thấy ảnh/video mới
        const QString uri = "file://" + QString::fromUtf8(QUrl::toPercentEncoding(remote, "/"));
        Adb::shell(serial, "am broadcast -a android.intent.action.MEDIA_SCANNER_SCAN_FILE -d " + shQuote(uri));
    }
    QString size;
    QRegularExpressionMatch m = QRegularExpression("\\((\\d+) bytes").match(out);
    if (m.hasMatch())
        size = " (" + humanSize(m.captured(1).toLongLong()) + ")";
    return {true, "→ " + remote + size};
}

QStringList userPackages(const QString &serial)
{
    QStringList pkgs;
    for (const QString &l : Adb::shell(serial, "pm list packages -3").split('\n'))
        if (l.startsWith("package:"))
            pkgs << l.mid(8).trimmed();
    pkgs.sort();
    return pkgs;
}

Outcome exportApp(const QString &serial, const QString &pkg, const QString &outDir)
{
    QStringList remotes;
    for (const QString &l : Adb::shell(serial, "pm path " + shQuote(pkg), 30000).split('\n'))
        if (l.trimmed().startsWith("package:"))
            remotes << l.trimmed().mid(8);
    if (remotes.isEmpty())
        return {false, "máy không có app " + pkg};
    QString ver = QRegularExpression("versionName=(\\S+)")
                      .match(Adb::shell(serial, "dumpsys package " + shQuote(pkg) + " | grep versionName", 30000))
                      .captured(1);
    QString name = pkg + (ver.isEmpty() ? QString() : "_" + ver);
    name.replace(QRegularExpression("[^A-Za-z0-9._-]"), "_");
    const QString obbRemote = "/sdcard/Android/obb/" + pkg;
    const bool hasObb = !Adb::shell(serial, "ls " + shQuote(obbRemote) + " 2>/dev/null").trimmed().isEmpty();

    // kéo về thư mục tạm (đường dẫn không dấu) rồi mới chép sang thư mục người dùng chọn
    QTemporaryDir tmp(QDir::tempPath() + "/pw_export_XXXXXX");
    if (!tmp.isValid())
        return {false, "không tạo được thư mục tạm trên PC"};
    QStringList entries;
    for (int i = 0; i < remotes.size(); ++i) {
        QString fn = QFileInfo(remotes[i]).fileName();
        if (fn.isEmpty() || entries.contains(fn))
            fn = QString("part%1.apk").arg(i);
        Adb::Result r = Adb::run(serial, {"pull", remotes[i], QDir::toNativeSeparators(tmp.path() + "/" + fn)}, 3600000);
        if (r.code != 0 || !QFileInfo::exists(tmp.path() + "/" + fn))
            return {false, "không lấy được " + fn + ": " + r.text().right(120)};
        entries << fn;
    }
    if (hasObb) {
        QDir().mkpath(tmp.path() + "/Android/obb");
        Adb::Result r = Adb::run(serial, {"pull", obbRemote, QDir::toNativeSeparators(tmp.path() + "/Android/obb/")}, 3 * 3600000);
        if (r.code != 0)
            return {false, "không lấy được dữ liệu OBB: " + r.text().right(120)};
        entries << "Android";
    }
    qint64 total = 0;
    for (const QString &e : entries)
        total += sizeOf(tmp.path() + "/" + e);
    QDir().mkpath(outDir);
    const qint64 freeB = QStorageInfo(outDir).bytesAvailable();
    if (freeB > 0 && freeB < total + 200LL * 1048576)
        return {false, QString("ổ đĩa lưu thiếu chỗ: cần ~%1, còn %2").arg(gb(total), gb(freeB))};

    if (entries.size() == 1) {                       // app 1 file, không OBB → .apk thường
        const QString dst = QDir(outDir).filePath(name + ".apk");
        QFile::remove(dst);
        if (!QFile::copy(tmp.path() + "/" + entries[0], dst))
            return {false, "không ghi được " + dst};
        return {true, QDir::toNativeSeparators(dst)};
    }
    // nhiều mảnh apk (+ OBB) → gói .apks (zip): PhoneWall / SAI cài lại đủ cả mảnh và OBB
    const QString zipTmp = tmp.path() + "/../" + QFileInfo(tmp.path()).fileName() + ".apks";
    QProcess p;
    Adb::hideWindow(p);
    p.start("tar", QStringList{"--format=zip", "-cf", QDir::toNativeSeparators(zipTmp), "-C",
                               QDir::toNativeSeparators(tmp.path())} + entries);
    const bool zipped = p.waitForStarted(5000) && p.waitForFinished(3 * 3600000) && p.exitCode() == 0
                        && QFileInfo(zipTmp).size() > 0;
    if (zipped) {
        const QString dst = QDir(outDir).filePath(name + ".apks");
        QFile::remove(dst);
        const bool ok = QFile::rename(zipTmp, dst) || QFile::copy(zipTmp, dst);
        QFile::remove(zipTmp);
        if (!ok)
            return {false, "không ghi được " + dst};
        return {true, QDir::toNativeSeparators(dst)};
    }
    QFile::remove(zipTmp);
    // không nén được → để nguyên thư mục: khi cài chọn HẾT các file .apk trong đó (và chép thư mục Android/obb)
    const QString dstDir = QDir(outDir).filePath(name);
    QDir(dstDir).removeRecursively();
    QDirIterator it(tmp.path(), QDir::Files, QDirIterator::Subdirectories);
    while (it.hasNext()) {
        const QString f = it.next();
        const QString dst = dstDir + "/" + QDir(tmp.path()).relativeFilePath(f);
        QDir().mkpath(QFileInfo(dst).path());
        if (!QFile::copy(f, dst))
            return {false, "không ghi được " + dst};
    }
    return {true, QDir::toNativeSeparators(dstDir) + " (thư mục - khi cài chọn hết các file .apk trong đó)"};
}

Outcome uninstall(const QString &serial, const QString &pkg)
{
    const QString out = Adb::run(serial, {"uninstall", pkg}, 120000).text();
    if (out.contains("Success"))
        return {true, "đã gỡ"};
    QString e = explainInstall(out);
    return {false, e.isEmpty() ? QString("máy không có app này") : e};
}

DiagInfo diagnose(const QString &serial)
{
    const QString out = Adb::shell(serial,
        "dumpsys power | grep -m1 mWakefulness=; "
        "dumpsys window | grep -E 'mCurrentFocus=|mDreamingLockscreen=|mShowingLockscreen=|"
        "isStatusBarKeyguard=|mKeyguardShowing=' ; wm size", 15000);
    DiagInfo info;
    QRegularExpressionMatch m = QRegularExpression("mWakefulness=(\\w+)").match(out);
    if (m.hasMatch())
        info.awake = m.captured(1).toLower() == "awake" ? 1 : 0;
    info.locked = QRegularExpression("(mDreamingLockscreen|mShowingLockscreen|isStatusBarKeyguard|mKeyguardShowing)=true")
                      .match(out).hasMatch();
    m = QRegularExpression("mCurrentFocus=Window\\{[^}]*?\\s(\\S+?)(?:/(\\S+?))?\\}").match(out);
    if (m.hasMatch())
        info.app = m.captured(1);
    m = QRegularExpression("Override size:\\s*(\\d+x\\d+)").match(out);
    if (!m.hasMatch())
        m = QRegularExpression("Physical size:\\s*(\\d+x\\d+)").match(out);
    if (m.hasMatch())
        info.size = m.captured(1);
    return info;
}

Display readDisplay(const QString &serial)
{
    const QString out = Adb::shell(serial, "wm size; wm density; settings get system font_scale", 15000);
    Display d;
    QRegularExpressionMatch m = QRegularExpression("Override size:\\s*(\\d+)x(\\d+)").match(out);
    if (!m.hasMatch())
        m = QRegularExpression("Physical size:\\s*(\\d+)x(\\d+)").match(out);
    if (m.hasMatch()) {
        d.w = m.captured(1).toInt();
        d.h = m.captured(2).toInt();
    }
    m = QRegularExpression("Override density:\\s*(\\d+)").match(out);
    if (!m.hasMatch())
        m = QRegularExpression("Physical density:\\s*(\\d+)").match(out);
    if (m.hasMatch())
        d.dpi = m.captured(1).toInt();
    m = QRegularExpression("(?m)^\\s*(\\d+(?:\\.\\d+)?)\\s*$").match(out);
    if (m.hasMatch())
        d.font = m.captured(1).toDouble();
    return d;
}

Outcome setDisplay(const QString &serial, const Display &d, bool setFont)
{
    QString cmd = QString("wm size %1x%2; wm density %3").arg(d.w).arg(d.h).arg(d.dpi);
    if (setFont)
        cmd += QString("; settings put system font_scale %1").arg(d.font, 0, 'f', 2);
    Adb::shell(serial, cmd, 20000);
    QThread::msleep(800);
    const Display now = readDisplay(serial);
    if (now.w != d.w || now.h != d.h || now.dpi != d.dpi)
        return {false, QString("máy vẫn báo %1x%2 · %3dpi (máy chặn đổi?)").arg(now.w).arg(now.h).arg(now.dpi)};
    return {true, QString("%1x%2 · %3dpi").arg(d.w).arg(d.h).arg(d.dpi) + (setFont ? QString(" · chữ %1").arg(d.font) : QString())};
}

Outcome setNavButtons(const QString &serial)
{
    Adb::shell(serial, "settings put global navigation_bar_gesture_while_hidden 0; "
                       "settings put global navigationbar_hide_bar_enabled 0; "
                       "cmd overlay enable-exclusive --category com.android.internal.systemui.navbar.threebutton 2>/dev/null",
               20000);
    return {true, "thanh điều hướng 3 nút"};
}

QList<QPair<QString, QString>> screenProfile(const QString &serial)
{
    const QString out = Adb::shell(serial,
        "echo \"A=$(getprop ro.build.version.release)\"; echo \"U=$(getprop ro.build.version.oneui)\"; "
        "wm size; wm density; echo \"F=$(settings get system font_scale)\"; "
        "echo \"G=$(settings get global navigation_bar_gesture_while_hidden)\"; "
        "echo \"N=$(settings get secure navigation_mode)\"; "
        "echo \"R=$(settings get system user_rotation)\"; echo \"X=$(settings get system accelerometer_rotation)\"; "
        "dumpsys window | grep -m1 mCurrentFocus", 20000);
    auto val = [&](const QString &key) {
        QRegularExpressionMatch m = QRegularExpression("(?m)^" + key + "=(.*)$").match(out);
        QString v = m.hasMatch() ? m.captured(1).trimmed() : QString();
        return v == "null" ? QString() : v;
    };
    const Display d = readDisplay(serial);
    QString oneui = val("U");
    if (oneui.size() >= 5 && oneui.toInt() > 0) {                    // 20500 → 2.5
        const int n = oneui.toInt();
        oneui = QString("%1.%2").arg(n / 10000).arg((n / 100) % 100);
    }
    const bool gesture = val("G") == "1" || val("N") == "2";
    QString app, ver;
    QRegularExpressionMatch m = QRegularExpression("mCurrentFocus=Window\\{[^}]*?\\s(\\S+?)(?:/(\\S+?))?\\}").match(out);
    if (m.hasMatch()) {
        app = m.captured(1);
        if (app.contains('.')) {
            QRegularExpressionMatch v = QRegularExpression("versionName=(\\S+)")
                                            .match(Adb::shell(serial, "dumpsys package " + shQuote(app) + " | grep -m1 versionName", 15000));
            if (v.hasMatch())
                ver = v.captured(1);
        }
    }
    return {
        {"Android", val("A")},
        {"One UI", oneui},
        {"Độ phân giải", d.w ? QString("%1x%2").arg(d.w).arg(d.h) : QString()},
        {"dpi", d.dpi ? QString::number(d.dpi) : QString()},
        {"Cỡ chữ", QString::number(d.font, 'g', 3)},
        {"Điều hướng", gesture ? QString("cử chỉ vuốt") : QString("3 nút")},
        {"Xoay", val("X") == "1" ? QString("tự xoay") : (val("R").isEmpty() || val("R") == "0") ? QString("khoá dọc")
                                                                                                 : QString("khoá NGANG")},
        {"App đang mở", app},
        {"Bản app", ver},
    };
}

Outcome resetDisplay(const QString &serial)
{
    Adb::shell(serial, "wm size reset; wm density reset", 20000);
    QThread::msleep(800);
    const Display now = readDisplay(serial);
    return {true, QString("về mặc định: %1x%2 · %3dpi").arg(now.w).arg(now.h).arg(now.dpi)};
}

QStringList launchableApps(const QString &serial)
{
    QSet<QString> pk;
    // Android 7+: liệt kê app có biểu tượng ngoài màn hình chính
    const QString out = Adb::shell(serial, "cmd package query-activities --brief -a android.intent.action.MAIN "
                                           "-c android.intent.category.LAUNCHER 2>/dev/null", 20000);
    for (const QString &l : out.split('\n')) {
        const QString t = l.trimmed();
        if (t.contains('/') && !t.contains(' '))
            pk.insert(t.section('/', 0, 0));
    }
    if (pk.isEmpty())                                     // máy cũ: app người dùng cài
        for (const QString &p : userPackages(serial))
            pk.insert(p);
    QStringList list = pk.values();
    list.sort();
    return list;
}

// Máy đã TẮT tự xoay mà đang lưu hướng ngang (do monkey cũ / bấm nút xoay) → đưa về dọc.
// Máy đang BẬT tự xoay thì để yên (người dùng muốn xoay theo cảm biến).
const char *kKeepPortrait =
    "[ \"$(settings get system accelerometer_rotation)\" = 0 ] && [ \"$(settings get system user_rotation)\" != 0 ] "
    "&& settings put system user_rotation 0; ";

// Lệnh shell mở app y như bấm icon ngoài màn hình chính. KHÔNG dùng "monkey" làm cách chính:
// monkey có thể tự xoay màn hình rồi KHOÁ luôn ở hướng ngang (ghi đè user_rotation) → máy xoay ngang
// dù đã khoá dọc. In ra LAUNCHED nếu mở được, NOAPP nếu máy không có app.
QString launchCmd(const QString &pkg)
{
    const QString p = shQuote(pkg);
    return "A=$(settings get system accelerometer_rotation); R=$(settings get system user_rotation); "
           "C=$(cmd package resolve-activity --brief -a android.intent.action.MAIN -c android.intent.category.LAUNCHER "
           + p + " 2>/dev/null | tail -n 1); "
           "case \"$C\" in */*) am start -a android.intent.action.MAIN -c android.intent.category.LAUNCHER "
           "-f 0x10200000 -n \"$C\" >/dev/null 2>&1 && echo LAUNCHED ;; "
           "*) O=$(monkey --pct-rotation 0 -p " + p + " -c android.intent.category.LAUNCHER 1 2>&1); "
           "case \"$O\" in *'No activities'*|*aborted*) echo NOAPP ;; *) echo LAUNCHED ;; esac; "
           // máy cũ không có resolve-activity: dùng monkey nhưng trả lại hướng màn hình như trước
           "settings put system accelerometer_rotation ${A:-0}; "
           "if [ \"$A\" = 0 ]; then settings put system user_rotation 0; else settings put system user_rotation ${R:-0}; fi ;; esac";
}

Outcome launchApp(const QString &serial, const QString &pkg, bool fresh)
{
    // máy đã tắt tự xoay → Android khoá theo hướng đã lưu (có thể là NGANG) → ép về dọc trước khi mở app
    QString cmd = QString("input keyevent 224; ") + kKeepPortrait;
    if (fresh)
        cmd += "am force-stop " + shQuote(pkg) + "; sleep 0.3; ";      // mở lại từ đầu → mọi máy cùng màn hình
    cmd += launchCmd(pkg);
    const QString out = Adb::shell(serial, cmd, 20000);
    if (out.contains("NOAPP") || !out.contains("LAUNCHED"))
        return {false, out.contains("NOAPP") ? QString("máy không có app này") : "không mở được: " + out.right(80)};
    return {true, "đã mở " + pkg};
}

const char *kDefaultKeepApps = "net.typeblog.socks com.genymobile.gnirehtet";

Outcome closeAllApps(const QString &serial, const QString &keepApps)
{
    // luôn giữ: màn hình chính, thanh hệ thống, bàn phím, điện thoại, + app mạng (đóng là máy mất mạng)
    QStringList keep = {"android", "com.android.systemui", "com.sec.android.app.launcher", "com.android.phone",
                        "com.samsung.android.honeyboard", "com.sec.android.inputmethod",
                        "com.google.android.inputmethod.latin", "com.android.shell"};
    static const QRegularExpression ok("^[A-Za-z0-9_.]+$");
    for (const QString &p : keepApps.split(QRegularExpression("[\\s,;]+"), Qt::SkipEmptyParts))
        if (ok.match(p).hasMatch())
            keep << p;
    const QString script =
        "KEEP=' " + keep.join(' ') + " '; "
        "KEEP=\"$KEEP$(settings get secure default_input_method | cut -d/ -f1) \"; "
        "input keyevent 3; n=0; "
        "for p in $( (dumpsys activity recents | grep -o 'A=[^ }]*' | sed 's/^A=//; s/^[0-9]*://; s/:.*//'; "
        "pm list packages -3 | sed 's/^package://') | sort -u ); do "
        "case \"$KEEP\" in *\" $p \"*) ;; *) am force-stop \"$p\" && n=$((n+1));; esac; done; echo CLOSED=$n";
    const QString out = Adb::shell(serial, script, 60000);
    QRegularExpressionMatch m = QRegularExpression("CLOSED=(\\d+)").match(out);
    if (!m.hasMatch())
        return {false, "lỗi: " + out.right(100)};
    return {true, QString("đã đóng %1 app").arg(m.captured(1))};
}

void forcePortrait(const QString &serial)
{
    // user_rotation chỉ khoá app "nghe lời"; app tự xoay theo cảm biến (như SocksDroid) vẫn quay ngang.
    // Android 10+: fixed-to-user-rotation buộc MỌI app theo hướng dọc. Android 9 không có lệnh này (bỏ qua).
    Adb::shell(serial, "settings put system accelerometer_rotation 0; settings put system user_rotation 0; "
                       "wm fixed-to-user-rotation enabled >/dev/null 2>&1", 10000);
}

Outcome unlockRotation(const QString &serial)
{
    Adb::shell(serial, "wm fixed-to-user-rotation default >/dev/null 2>&1", 10000);
    return {true, "đã bỏ ép dọc (app được tự xoay như bình thường)"};
}

Outcome lockPortrait(const QString &serial)
{
    forcePortrait(serial);
    auto probe = [&] {
        return Adb::shell(serial,
            "echo \"ROT=$(dumpsys input | grep -m1 -oE 'SurfaceOrientation: [0-9]' | grep -oE '[0-9]$')\"; wm size; "
            "dumpsys window | grep -oE 'mLastOrientation=-?[0-9]+|mLastWindowForcedOrientation=-?[0-9]+|mUserRotation=[0-9]+' | head -4",
            15000);
    };
    auto num = [](const QString &out, const QString &re) {
        QRegularExpressionMatch m = QRegularExpression(re).match(out);
        return m.hasMatch() ? m.captured(1) : QString();
    };
    // bật tự xoay rồi tắt lại: buộc Android tính lại hướng (chỉ đặt user_rotation đôi khi không ăn ngay)
    Adb::shell(serial, "settings put system user_rotation 0; settings put system accelerometer_rotation 1; sleep 0.4; "
                       "settings put system user_rotation 0; settings put system accelerometer_rotation 0", 10000);
    sleepS(1.0);
    QString out = probe();
    QStringList notes;
    // độ phân giải bị đặt "ngang" (rộng > cao) → máy coi màn hình gốc là ngang, khoá dọc vô tác dụng
    const QString pw = num(out, "Physical size: (\\d+)x"), ph = num(out, "Physical size: \\d+x(\\d+)");
    const QString ow = num(out, "Override size: (\\d+)x"), oh = num(out, "Override size: \\d+x(\\d+)");
    if (!ow.isEmpty() && ph.toInt() > pw.toInt() && ow.toInt() > oh.toInt()) {
        Adb::shell(serial, QString("wm size %1x%2").arg(oh, ow), 10000);
        notes << QString("độ phân giải bị đặt ngang %1x%2 → đã đổi thành %3x%4").arg(ow, oh, oh, ow);
        sleepS(1.0);
        out = probe();
    }
    const QString rot = num(out, "ROT=(\\d)");
    const QString appWants = num(out, "mLastOrientation=(-?\\d+)");
    if (rot == "0" || rot.isEmpty())
        return {true, notes.isEmpty() ? QString("đã khoá dọc") : "đã khoá dọc · " + notes.join(" · ")};
    // app tự ép ngang: 0 = ngang, 6 = ngang theo cảm biến, 8 = ngang ngược, 11 = ngang theo người dùng
    // 0 ngang, 6 ngang theo cảm biến, 8 ngang ngược, 11 ngang theo người dùng, 4/10 xoay theo cảm biến
    if (appWants == "0" || appWants == "6" || appWants == "8" || appWants == "11" || appWants == "4" || appWants == "10")
        return {false, "app đang mở tự xoay theo cảm biến / ép ngang. Android 9 không ép dọc được app này → "
                       "dựng điện thoại đứng (dọc) trên giá"};
    return {false, QString("vẫn ngang (hướng %1, app yêu cầu %2) → gửi dòng này cho Claude").arg(rot, appWants.isEmpty() ? "?" : appWants)};
}

Outcome wake(const QString &serial)
{
    // bật màn hình → mở khoá vuốt → app đang mở hiện lại: giữ màn hình DỌC (trước đây hay hiện ngang)
    Adb::shell(serial, QString(kKeepPortrait) + "input keyevent 224; sleep 0.5; wm dismiss-keyguard; sleep 0.3; " + kKeepPortrait);
    sleepS(1);
    if (diagnose(serial).locked)
        return {false, "vẫn khóa (máy có mật khẩu/mã PIN → mở tay)"};
    return {true, "đã bật màn hình"};
}

bool waitBoot(const QString &serial, int timeoutSec)
{
    const double end = nowS() + timeoutSec;
    while (nowS() < end) {
        if (Adb::listDevices().contains(serial) && Adb::shell(serial, "getprop sys.boot_completed", 10000).endsWith("1"))
            return true;
        sleepS(4);
    }
    return false;
}

Outcome reboot(const QString &serial, const LogFn &step)
{
    auto wentDown = [&](int waitSec) {
        const double end = nowS() + waitSec;
        while (nowS() < end) {
            sleepS(1.5);
            if (!Adb::listDevices().contains(serial))
                return true;
            if (!Adb::shell(serial, "getprop sys.boot_completed", 6000).endsWith("1"))
                return true;
        }
        return false;
    };
    // máy hãng khác nhau chặn cách khác nhau → thử lần lượt
    const QList<QPair<QString, QStringList>> tries = {
        {"adb reboot", {"reboot"}},
        {"shell reboot", {"shell", "reboot"}},
        {"svc power reboot", {"shell", "svc power reboot"}},
        {"am REBOOT", {"shell", "am start -a android.intent.action.REBOOT"}},
    };
    QStringList errs;
    bool down = false;
    for (const auto &t : tries) {
        const QString out = Adb::run(serial, t.second, 30000).text();
        step(t.first + (out.isEmpty() ? QString() : " → " + out.right(80)));
        if (wentDown(15)) {
            down = true;
            break;
        }
        errs << t.first + ": " + (out.isEmpty() ? QString("máy không tắt") : out.right(60));
    }
    if (!down)
        return {false, "máy không chịu khởi động lại — " + errs.join(" | ")};
    step("đang khởi động lại...");
    sleepS(8);
    if (!waitBoot(serial, 300))
        return {false, "sau 5 phút chưa thấy máy lên lại (máy kẹt khởi động / cáp lỏng?)"};
    sleepS(4);
    Adb::shell(serial, "input keyevent 224; sleep 1; wm dismiss-keyguard", 15000);
    QString msg = "đã khởi động xong";
    if (diagnose(serial).locked)
        msg += " · ⚠ máy có mật khẩu/PIN: mở khoá tay";
    return {true, msg};
}

// ---------------------------------------------------------------- proxy
static std::optional<Proxy> parseProxyLine(QString line, const QString &defaultType)
{
    Proxy p;
    p.type = defaultType;
    QRegularExpressionMatch m = QRegularExpression("^(socks5h?|socks4a?|socks|https?)://",
                                                   QRegularExpression::CaseInsensitiveOption).match(line);
    if (m.hasMatch()) {
        const QString t = m.captured(1).toLower();
        p.type = t.startsWith("socks4") ? "socks4" : t.startsWith("socks") ? "socks5" : "http";
        line = line.mid(m.capturedLength());
    }
    auto isPort = [](const QString &x) { return QRegularExpression("^\\s*\\d{1,5}\\s*$").match(x).hasMatch(); };
    auto isHost = [](const QString &x) {
        return QRegularExpression("^\\s*(\\d{1,3}(\\.\\d{1,3}){3}|[A-Za-z0-9-]+(\\.[A-Za-z0-9-]+)+)\\s*$").match(x).hasMatch();
    };
    QString host, port, user, pw;
    const QStringList parts = line.split(':');
    if (line.contains('@')) {
        const QString a = line.section('@', 0, -2).trimmed(), b = line.section('@', -1).trimmed();
        const QStringList bp = b.split(':'), ap = a.split(':');
        if (bp.size() == 2 && isHost(bp[0]) && isPort(bp[1])) {            // user:pass@host:port
            host = bp[0]; port = bp[1];
            user = a.section(':', 0, 0); pw = a.section(':', 1);
        } else if (ap.size() == 2 && isHost(ap[0]) && isPort(ap[1])) {     // host:port@user:pass
            host = ap[0]; port = ap[1];
            user = b.section(':', 0, 0); pw = b.section(':', 1);
        } else {
            return std::nullopt;
        }
    } else if (parts.size() == 2 && isPort(parts[1])) {                    // host:port
        host = parts[0]; port = parts[1];
    } else if (parts.size() >= 4 && isPort(parts[1])) {                    // host:port:user:pass
        host = parts[0]; port = parts[1];
        user = parts[2]; pw = parts.mid(3).join(':');
    } else if (parts.size() >= 4 && isPort(parts.last()) && isHost(parts[parts.size() - 2])) {   // user:pass:host:port
        host = parts[parts.size() - 2]; port = parts.last();
        user = parts[0]; pw = parts.mid(1, parts.size() - 3).join(':');
    } else {
        return std::nullopt;
    }
    host = host.trimmed();
    port = port.trimmed();
    bool ok = false;
    const int pn = port.toInt(&ok);
    if (host.isEmpty() || !ok || pn <= 0 || pn >= 65536)
        return std::nullopt;
    p.host = host;
    p.port = pn;
    p.user = user.trimmed();
    p.pass = pw.trimmed();
    p.raw = QString("%1:%2").arg(host).arg(pn) + (p.user.isEmpty() ? QString() : QString(":%1:%2").arg(p.user, p.pass));
    if (p.type != "http")
        p.raw = p.type + "://" + p.raw;
    return p;
}

QString proxyRawAs(const Proxy &p, const QString &type)
{
    QString raw = p.raw;
    raw.remove(QRegularExpression("^[a-z0-9]+://"));
    return type == "http" ? raw : type + "://" + raw;
}

std::optional<Proxy> parseProxy(const QString &text, const QString &defaultType)
{
    QString line = text.trimmed();
    if (line.startsWith(QChar(0xFEFF)))
        line = line.mid(1).trimmed();
    if (line.isEmpty() || line.startsWith('#'))
        return std::nullopt;
    line.replace(QRegularExpression("\\[([^\\]]+)\\]\\([^)]*\\)"), "\\1");        // [ip:port](https://..) → ip:port
    auto p = parseProxyLine(line, defaultType);
    if (!p) {
        QString alt = line;
        alt.replace(QRegularExpression("\\s*[|;\\t]\\s*|\\s+"), ":");                // copy từ Excel: cách bằng tab / dấu cách / |
        if (alt != line)
            p = parseProxyLine(alt, defaultType);
    }
    return p;
}

QList<Proxy> loadProxyFile(const QString &path, int *bad)
{
    QList<Proxy> good;
    int nBad = 0;
    QFile f(path);
    if (f.open(QIODevice::ReadOnly)) {
        const QStringList lines = QString::fromUtf8(f.readAll()).split('\n');
        for (QString l : lines) {
            l = l.trimmed();
            if (l.startsWith(QChar(0xFEFF)))
                l = l.mid(1);
            if (l.isEmpty() || l.startsWith('#'))
                continue;
            if (auto p = parseProxy(l))
                good << *p;
            else
                ++nBad;
        }
    }
    if (bad)
        *bad = nBad;
    return good;
}

// Điền xong 1 máy → xoá đúng dòng proxy đó khỏi file, chép sang <tên>_dadung.txt (kèm máy + giờ) để không mất.
// Lần sau mở lại, file chỉ còn proxy chưa dùng → máy tiếp theo lấy dòng đầu.
bool consumeProxyLine(const QString &path, const Proxy &p, const QString &name)
{
    static QMutex m;                                  // nhiều máy điền song song → ghi file lần lượt
    QMutexLocker l(&m);
    QFile f(path);
    if (!f.open(QIODevice::ReadOnly))
        return false;
    QStringList lines = QString::fromUtf8(f.readAll()).split('\n');
    f.close();
    int hit = -1;
    for (int i = 0; i < lines.size() && hit < 0; ++i) {
        QString t = lines[i].trimmed();
        if (t.startsWith(QChar(0xFEFF)))
            t = t.mid(1);
        if (t.isEmpty() || t.startsWith('#'))
            continue;
        if (auto q = parseProxy(t); q && q->raw == p.raw)
            hit = i;
    }
    if (hit < 0)
        return false;
    const QString used = lines.takeAt(hit).trimmed();
    while (!lines.isEmpty() && lines.last().trimmed().isEmpty())
        lines.removeLast();
    QSaveFile out(path);
    if (!out.open(QIODevice::WriteOnly))
        return false;
    out.write((lines.join('\n') + (lines.isEmpty() ? "" : "\n")).toUtf8());
    if (!out.commit())
        return false;
    QFileInfo fi(path);
    QFile log(fi.dir().filePath(fi.completeBaseName() + "_dadung.txt"));
    if (log.open(QIODevice::Append | QIODevice::Text))
        log.write(QString("%1\t%2\t%3\n").arg(used, name, QDateTime::currentDateTime().toString("yyyy-MM-dd HH:mm:ss")).toUtf8());
    return true;
}

void saveProxyAssignment(const QString &serial, const QString &name, const Proxy &p)
{
    static QMutex m;
    QMutexLocker l(&m);
    const QString file = QCoreApplication::applicationDirPath() + "/proxy_assigned.json";
    QJsonObject data;
    QFile f(file);
    if (f.open(QIODevice::ReadOnly))
        data = QJsonDocument::fromJson(f.readAll()).object();
    f.close();
    QJsonObject e;
    e["name"] = name;
    e["proxy"] = p.raw;
    e["time"] = QDateTime::currentDateTime().toString("yyyy-MM-dd HH:mm:ss");
    data[serial] = e;
    QSaveFile out(file);
    if (out.open(QIODevice::WriteOnly)) {
        out.write(QJsonDocument(data).toJson(QJsonDocument::Indented));
        out.commit();
    }
}

// ---------------------------------------------------------------- UiAuto
UiAuto::UiAuto(const QString &serial, LogFn log) : m_serial(serial), m_log(std::move(log)) {}

QString UiAuto::sh(const QString &cmd, int timeoutMs) { return Adb::shell(m_serial, cmd, timeoutMs); }

QList<UiNode> UiAuto::dump()
{
    static const QRegularExpression boundsRe("\\[(-?\\d+),(-?\\d+)\\]\\[(-?\\d+),(-?\\d+)\\]");
    for (int attempt = 0; attempt < 6; ++attempt) {
        const QString out = sh("uiautomator dump /sdcard/pw_ui.xml >/dev/null 2>&1; cat /sdcard/pw_ui.xml", 30000);
        const int a = out.indexOf("<hierarchy"), b = out.lastIndexOf("</hierarchy>");
        if (a >= 0 && b > a) {
            QXmlStreamReader xml(out.mid(a, b - a + int(strlen("</hierarchy>"))));
            QList<UiNode> nodes;
            while (!xml.atEnd()) {
                if (xml.readNext() == QXmlStreamReader::StartElement && xml.name() == QLatin1String("node")) {
                    UiNode n;
                    for (const QXmlStreamAttribute &at : xml.attributes())
                        n.a[at.name().toString()] = at.value().toString();
                    QRegularExpressionMatch m = boundsRe.match(n.a.value("bounds"));
                    if (!m.hasMatch())
                        continue;
                    n.box = QRect(QPoint(m.captured(1).toInt(), m.captured(2).toInt()),
                                  QPoint(m.captured(3).toInt() - 1, m.captured(4).toInt() - 1));
                    nodes << n;
                }
            }
            if (!xml.hasError()) {
                m_nodes = nodes;
                return nodes;
            }
            sleepS(0.6);
            continue;
        }
        sleepS(0.8);
    }
    throw fail("không đọc được màn hình (uiautomator lỗi - màn hình tắt/khóa?)");
}

NodeOpt UiAuto::find(const QString &text, const QString &cls, const QString &rid, const QSet<QString> &texts) const
{
    for (const UiNode &n : m_nodes) {
        if (!text.isEmpty() && n.text() != text)
            continue;
        if (!texts.isEmpty() && !texts.contains(n.text().toLower()))
            continue;
        if (!cls.isEmpty() && !n.cls().endsWith(cls))
            continue;
        if (!rid.isEmpty() && n.rid() != rid)
            continue;
        return n;
    }
    return std::nullopt;
}

NodeOpt UiAuto::waitFor(const std::function<NodeOpt()> &fn, double timeoutSec)
{
    const double end = nowS() + timeoutSec;
    while (true) {
        dump();
        NodeOpt r = fn();
        if (r || nowS() > end)
            return r;
        sleepS(0.3);
    }
}

bool UiAuto::waitUntil(const std::function<bool()> &fn, double timeoutSec)
{
    const double end = nowS() + timeoutSec;
    while (true) {
        dump();
        if (fn())
            return true;
        if (nowS() > end)
            return false;
        sleepS(0.3);
    }
}

NodeOpt UiAuto::waitStable(const std::function<NodeOpt()> &fn, double timeoutSec)
{
    // đợi phần tử xuất hiện VÀ đứng yên giữa 2 lần đọc (hết hiệu ứng, bàn phím bật xong)
    const double end = nowS() + timeoutSec;
    NodeOpt last;
    while (true) {
        dump();
        NodeOpt n = fn();
        if (n && last && n->box == last->box)
            return n;
        if (nowS() > end)
            return n;
        last = n;
        sleepS(0.3);
    }
}

void UiAuto::tap(const UiNode &n)
{
    const QPoint c = n.center();
    sh(QString("input tap %1 %2").arg(c.x()).arg(c.y()));
}

QSize UiAuto::screenSize() const
{
    int w = 0, h = 0;
    for (const UiNode &n : m_nodes) {
        w = std::max(w, n.box.right() + 1);
        h = std::max(h, n.box.bottom() + 1);
    }
    return QSize(w ? w : 720, h ? h : 1280);
}

void UiAuto::scroll(bool towardBottom)
{
    const QSize s = screenSize();
    const int x = s.width() / 2;
    const int a = towardBottom ? int(s.height() * 0.7) : int(s.height() * 0.35);
    const int b = towardBottom ? int(s.height() * 0.35) : int(s.height() * 0.75);
    sh(QString("input swipe %1 %2 %1 %3 400").arg(x).arg(a).arg(b));
    sleepS(0.6);
}

NodeOpt UiAuto::findRow(const QString &text, int tries)
{
    // app đã mở sẵn có thể đang cuộn ở giữa: tìm tại chỗ → cuộn lên đầu → cuộn xuống dần
    NodeOpt n = waitStable([&] { return find(text); }, 2);
    if (n)
        return n;
    for (int i = 0; i < 3; ++i) {
        scroll(false);
        n = waitStable([&] { return find(text); }, 2);
        if (n)
            return n;
    }
    for (int i = 0; i < tries; ++i) {
        scroll(true);
        n = waitStable([&] { return find(text); }, 3);
        if (n)
            return n;
    }
    throw fail(QString("không thấy mục '%1'").arg(text));
}

bool UiAuto::keyboardShown()
{
    return sh("dumpsys input_method | grep -m1 -o 'mInputShown=[a-z]*'", 8000).contains("true");
}

void UiAuto::hideKeyboard()
{
    // máy nằm ngang: bàn phím chiếm cả màn hình, che nút OK của hộp thoại → bấm OK trúng bàn phím
    if (!keyboardShown())
        return;
    sh("input keyevent 4");                                       // BACK khi bàn phím mở = chỉ ẩn bàn phím
    waitUntil([&] { return !keyboardShown(); }, 3);
    dump();
}

void UiAuto::closeDialog()
{
    dump();
    if (!dialogEdit())
        return;
    NodeOpt cancel = find({}, {}, "android:id/button2");
    if (!cancel)
        cancel = find({}, {}, {}, {"cancel", "huỷ", "hủy"});
    if (cancel)
        tap(*cancel);
    else
        sh("input keyevent 4");
    waitUntil([&] { return !dialogEdit(); }, 6);
    if (dialogEdit()) {                              // còn bàn phím che → back thêm lần nữa
        sh("input keyevent 4");
        waitUntil([&] { return !dialogEdit(); }, 4);
    }
}

void UiAuto::clearEdit(UiNode edit, bool secret)
{
    for (int attempt = 0; attempt < 4; ++attempt) {
        const QString cur = edit.text();
        if (attempt > 0 && cur.isEmpty())
            return;
        const int n = !cur.isEmpty() ? cur.size() + 3 : ((secret || attempt == 0) ? 64 : 0);
        sh("input keyevent 123");                                   // về cuối ô
        if (attempt < 2 && m_multiOk != 0) {
            QStringList codes;
            for (int i = 0; i < n; ++i)
                codes << "67";
            sh("input keyevent " + codes.join(' '));                // xoá nhiều ký tự trong 1 lệnh
        } else {                                                    // máy cũ: xoá từng ký tự
            for (int i = 0; i < n; ++i)
                sh("input keyevent 67");
        }
        dump();
        if (NodeOpt e = dialogEdit())
            edit = *e;
        if (m_multiOk < 0 && !secret && !cur.isEmpty() && n > 2)
            m_multiOk = edit.text().size() < cur.size() - 1 ? 1 : 0;
    }
}

void UiAuto::setEditPref(const QString &title, const QString &value, bool secret, bool verifySummary, int retries)
{
    QString err;
    for (int attempt = 1; attempt <= retries; ++attempt) {
        try {
            closeDialog();
            log("điền " + title + (attempt > 1 ? QString(" (thử lại lần %1)").arg(attempt) : QString()));
            tap(*findRow(title));
            NodeOpt edit = waitStable([&] { return dialogEdit(); }, 10);
            if (!edit)
                throw fail(QString("không mở được ô '%1'").arg(title));
            tap(*edit);
            if (NodeOpt e2 = waitStable([&] { return dialogEdit(); }, 5))   // đợi bàn phím bật xong
                edit = e2;
            clearEdit(*edit, secret);
            if (!value.isEmpty()) {
                QString v = value;
                v.replace(" ", "%s");
                sh("input text " + shQuote(v));
            }
            hideKeyboard();
            if (!dialogEdit())
                throw fail("hộp thoại bị đóng khi ẩn bàn phím");
            if (!secret) {
                waitUntil([&] { NodeOpt e = dialogEdit(); return e && e->text() == value; }, 4);
                NodeOpt e = dialogEdit();
                const QString got = e ? e->text() : QString();
                if (got != value)
                    throw fail(QString("máy nhận '%1' thay vì '%2'").arg(got, value));
            } else {
                dump();
            }
            NodeOpt ok = waitStable([&] {
                NodeOpt b = find({}, {}, "android:id/button1");
                return b ? b : find({}, {}, {}, {"ok", "đồng ý"});
            }, 5);
            if (!ok)
                throw fail("không thấy nút OK");
            tap(*ok);
            if (!waitUntil([&] { return !dialogEdit(); }, 8))
                throw fail("hộp thoại không đóng");
            if (verifySummary && !waitUntil([&] { return bool(find(value)); }, 5))
                throw fail(QString("'%1' chưa lưu được giá trị mới").arg(title));
            return;
        } catch (const std::exception &e) {
            err = QString::fromStdString(e.what());
            log(title + ": " + err);
        }
    }
    throw fail(title + ": " + err);
}

NodeOpt UiAuto::rowCheckbox(const QString &title) const
{
    NodeOpt row = find(title);
    if (!row)
        return std::nullopt;
    const int cy = row->box.center().y();
    NodeOpt best;
    int bestD = 1 << 30;
    for (const UiNode &n : m_nodes) {
        if (n.a.value("checkable") != "true" || n.cls().contains("Switch"))
            continue;
        const int d = std::abs(n.box.center().y() - cy);
        if (d < bestD) {
            bestD = d;
            best = n;
        }
    }
    if (!best || bestD > 150)
        return std::nullopt;
    return best;
}

void UiAuto::setCheckboxRow(const QString &title, bool want, int retries)
{
    for (int i = 0; i < retries; ++i) {
        findRow(title);
        NodeOpt box = rowCheckbox(title);
        if (!box)
            throw fail(QString("không thấy ô tick '%1'").arg(title));
        if (box->checked() == want)
            return;
        log(QString(want ? "tick " : "bỏ tick ") + title);
        tap(*box);
        // đợi máy đổi trạng thái thật (máy lag) rồi mới kiểm tra, tránh bấm 2 lần thành bỏ tick
        if (waitUntil([&] { NodeOpt b = rowCheckbox(title); return b && b->checked() == want; }, 8))
            return;
    }
    throw fail(QString("không tick được '%1'").arg(title));
}

// ---------------------------------------------------------------- SocksDroid
static const char *kSocksPkg = "net.typeblog.socks";

static NodeOpt socksSwitch(const UiAuto &ui)
{
    NodeOpt s = ui.find({}, "Switch");
    return s ? s : ui.find({}, "SwitchCompat");
}

static bool onSocksScreen(const UiAuto &ui)
{
    if (ui.find("Server IP") || ui.find("Server Port") || socksSwitch(ui))
        return true;
    for (const UiNode &n : ui.nodes())
        if (n.a.value("package") == kSocksPkg)
            return true;
    return false;
}

Outcome setPhoneWifi(const QString &serial, bool on)
{
    // Trạng thái THẬT: "dumpsys wifi" (Wi-Fi is enabled/disabled); thiếu thì xem settings wifi_on
    auto state = [&]() -> int {                          // 1 bật, 0 tắt, -1 không rõ
        const QString d = Adb::shell(serial, "dumpsys wifi | grep -m1 -oE 'Wi-Fi is (enabled|disabled|enabling|disabling)'", 10000);
        if (d.contains("is enabled") || d.contains("is enabling"))
            return 1;
        if (d.contains("is disabled") || d.contains("is disabling"))
            return 0;
        const QString v = Adb::shell(serial, "settings get global wifi_on", 8000).trimmed();
        return (v == "1" || v == "2") ? 1 : (v == "0" || v == "3") ? 0 : -1;
    };
    auto reached = [&](double sec) {
        for (int i = 0; i < int(sec * 2); ++i) {
            if (state() == int(on))
                return true;
            sleepS(0.5);
        }
        return state() == int(on);
    };
    // Bật xong: WiFi BẬT nhưng có thể CHƯA VÀO MẠNG NÀO (máy chưa lưu mật khẩu WiFi) → thanh trạng thái
    // không hiện biểu tượng WiFi, nhìn như "chưa bật". Báo rõ đang vào mạng nào.
    auto report = [&](const QString &how) -> Outcome {
        if (!on)
            return {true, "đã tắt WiFi" + how};
        QString ssid, ip;
        for (int i = 0; i < 10 && ip.isEmpty(); ++i) {       // chờ máy tự vào mạng đã lưu (tối đa ~10 giây)
            const QString o = Adb::shell(serial,
                "ip -f inet addr show wlan0 | grep -m1 -oE 'inet [0-9.]+'; "
                "dumpsys wifi | grep -m1 -oE 'mWifiInfo SSID: [^,]*'", 10000);
            QRegularExpressionMatch m = QRegularExpression("inet ([0-9.]+)").match(o);
            if (m.hasMatch())
                ip = m.captured(1);
            m = QRegularExpression("SSID: ([^\\r\\n]*)").match(o);
            if (m.hasMatch())
                ssid = m.captured(1).trimmed().remove('"');
            if (ip.isEmpty())
                sleepS(1.0);
        }
        if (!ip.isEmpty())
            return {true, QString("đã bật WiFi%1 · đang vào mạng \"%2\" (%3)").arg(how, ssid.isEmpty() || ssid.contains("unknown") ? "?" : ssid, ip)};
        return {true, "đã bật WiFi" + how + " · nhưng CHƯA VÀO MẠNG NÀO (máy chưa lưu WiFi / sai mật khẩu) → "
                                         "biểu tượng WiFi chưa hiện trên thanh trạng thái"};
    };
    if (state() == int(on))
        return report(" (đã bật sẵn)");

    QStringList tried;
    // Cách 1: lệnh hệ thống
    tried << "lệnh svc";
    Adb::shell(serial, on ? "svc wifi enable" : "svc wifi disable", 10000);
    if (reached(4))
        return report("");

    // Các cách sau phải bấm trên màn hình → bật màn hình, mở khoá vuốt
    wake(serial);
    UiAuto ui(serial);
    static const QRegularExpression wifiName("(?i)wi[-‑ ]?fi|wlan|ワイファイ");
    static const QRegularExpression offOn("(?i)^(on|off|bật|tắt|オン|オフ)$");
    auto isSwitchNode = [](const UiNode &n) {
        const QString cls = n.a.value("class");
        return n.a.value("checkable") == "true" || cls.endsWith("Switch") || cls.endsWith("SwitchCompat")
               || cls.endsWith("ToggleButton") || cls.endsWith("CheckBox");
    };
    // đọc màn hình: lỗi (đang chuyển cảnh) thì thử lại, KHÔNG bỏ cả quy trình
    auto tryDump = [&]() {
        for (int i = 0; i < 3; ++i) {
            try {
                ui.dump();
                return true;
            } catch (const std::exception &) {
                sleepS(0.8);
            }
        }
        return false;
    };

    // Cách 2: kéo bảng nhanh (Quick Settings) → bấm ô WiFi
    tried << "bảng nhanh";
    ui.sh("cmd statusbar expand-settings");
    sleepS(1.5);
    if (tryDump()) {
        for (const UiNode &n : ui.nodes()) {
            const QString label = n.a.value("content-desc") + " " + n.a.value("text");
            if (!wifiName.match(label).hasMatch() || n.box.height() > ui.screenSize().height() / 4)
                continue;
            ui.tap(n);                                      // ô WiFi (bấm được dù nút hay chữ)
            const bool ok = reached(6);
            ui.sh("cmd statusbar collapse");
            if (ok)
                return report(" (bấm ô WiFi ở bảng nhanh)");
            break;
        }
    } else {
        tried.last() += " (không đọc được màn hình)";
    }
    ui.sh("cmd statusbar collapse");

    // Cách 3: bảng WiFi Android 10 / trang Cài đặt > WiFi → gạt công tắc
    for (const QString &act : {QStringLiteral("android.settings.panel.action.WIFI"), QStringLiteral("android.settings.WIFI_SETTINGS")}) {
        tried << (act.contains("panel") ? "bảng WiFi" : "Cài đặt WiFi");
        ui.sh("am start -a " + act + " >/dev/null 2>&1");
        sleepS(2.0);
        if (!tryDump()) {
            tried.last() += " (không đọc được màn hình)";
            ui.sh("input keyevent 4");
            continue;
        }
        std::optional<UiNode> best;
        for (const UiNode &n : ui.nodes()) {                 // công tắc / chữ On-Off nằm nửa trên màn hình
            if (n.box.center().y() > ui.screenSize().height() / 2)
                continue;
            if (isSwitchNode(n) || offOn.match(n.a.value("text").trimmed()).hasMatch())
                if (!best || n.box.top() < best->box.top())
                    best = n;
        }
        if (best) {
            ui.tap(*best);
            const bool ok = reached(6);
            ui.sh("input keyevent 4; input keyevent 3");
            if (ok)
                return report(QString(" (%1)").arg(tried.last()));
        } else {
            tried.last() += " (không thấy công tắc)";
            ui.sh("input keyevent 4");
        }
    }
    ui.sh("input keyevent 3");
    if (diagnose(serial).locked)
        return {false, "máy đang khoá mật khẩu/mã PIN → mở khoá tay rồi chạy lại"};
    if (on && Adb::shell(serial, "settings get global airplane_mode_on", 8000).trimmed() == "1")
        return {false, "máy đang bật Chế độ máy bay → tắt trên bảng nhanh rồi chạy lại"};
    return {false, QString("không %1 được WiFi (đã thử: %2) → gửi dòng này cho Claude")
                       .arg(on ? "bật" : "tắt", tried.join(", "))};
}

Outcome fillSocksDroid(const QString &serial, const Proxy &p, bool start, const LogFn &log)
{
    UiAuto ui(serial, log);
    try {
        ui.sh("input keyevent 224");                                   // bật màn hình nếu đang tắt
        forcePortrait(serial);                                         // máy nằm ngang → bàn phím che hộp thoại
        sleepS(0.8);
        ui.dump();
        if (!onSocksScreen(ui)) {
            // SocksDroid đã mở sẵn nhưng đang ở nền → đưa lên (KHÔNG tắt app, giữ nguyên cài đặt)
            if (!ui.sh(QString("pm list packages %1").arg(kSocksPkg)).contains(kSocksPkg))
                return {false, "máy chưa cài SocksDroid"};
            ui.log("đưa SocksDroid lên màn hình");
            ui.sh(launchCmd(kSocksPkg));
            if (!ui.waitUntil([&] { return onSocksScreen(ui); }, 20))
                return {false, "không thấy màn hình SocksDroid (máy đang khóa màn hình?)"};
        }
        ui.closeDialog();                                              // hộp thoại còn mở từ trước
        ui.dump();
        NodeOpt sw = socksSwitch(ui);
        if (sw && sw->checked()) {                                     // đang chạy → tắt để sửa
            ui.log("tắt kết nối cũ");
            ui.tap(*sw);
            ui.waitUntil([&] { NodeOpt s = socksSwitch(ui); return s && !s->checked(); }, 8);
        }
        ui.setEditPref("Server IP", p.host, false, true);
        ui.setEditPref("Server Port", QString::number(p.port), false, true);
        const bool auth = !p.user.isEmpty();
        ui.setCheckboxRow("Username & Password Authentication", auth);
        if (auth) {
            ui.setEditPref("Username", p.user);
            ui.setEditPref("Password", p.pass, true);
        }
        const QString msg = QString("%1:%2").arg(p.host).arg(p.port) + (auth ? QString(" (%1)").arg(p.user) : QString());
        if (!start)
            return {true, msg + " - đã điền"};
        ui.log("bật kết nối");
        sw.reset();
        for (int i = 0; i < 5 && !sw; ++i) {
            ui.dump();
            sw = socksSwitch(ui);
            if (!sw)
                ui.scroll(false);
        }
        if (!sw)
            return {false, msg + " - đã điền nhưng không thấy nút bật"};
        ui.tap(*sw);
        auto dialogBtn = [&]() -> NodeOpt {
            NodeOpt b = ui.find({}, {}, "android:id/button1");
            return b ? b : ui.find({}, {}, {}, {"ok", "đồng ý", "allow", "cho phép"});
        };
        auto isOn = [&] { NodeOpt s = socksSwitch(ui); return s && s->checked(); };
        ui.waitUntil([&] { return bool(dialogBtn()) || isOn(); }, 10);
        if (!isOn() && dialogBtn()) {                                  // hộp thoại cho phép VPN (lần đầu)
            if (NodeOpt ok = ui.waitStable(dialogBtn, 5))
                ui.tap(*ok);
            ui.waitUntil(isOn, 10);
        }
        if (isOn())
            return {true, msg + " - đã BẬT"};
        return {false, msg + " - đã điền nhưng chưa bật được (xem màn hình máy)"};
    } catch (const std::exception &e) {
        return {false, QString::fromStdString(e.what())};
    }
}


// ---- Đèn pin ----
// Android không có lệnh adb bật đèn pin → mở bảng cài đặt nhanh, tìm ô "Đèn pin" bằng uiautomator rồi bấm vào.
namespace {
struct TorchTile { bool found = false; int x = 0, y = 0; int state = -1; };   // state: 1 bật, 0 tắt, -1 không rõ

TorchTile findTorchTile(const QString &xml)
{
    static const QStringList kNames = {"flashlight", "torch", "đèn pin", "den pin", "ライト", "懐中電灯", "フラッシュ", "手電筒", "손전등"};
    static const QStringList kOn = {"on", "bật", "オン", "켜짐", "開啟"};
    static const QStringList kOff = {"off", "tắt", "オフ", "꺼짐", "關閉"};
    struct Node { QString desc; QRect r; bool clickable = false, checkable = false, checked = false; };
    QXmlStreamReader rd(xml);
    QList<Node> stack;
    TorchTile best;
    int bestScore = -1;
    auto parseBounds = [](const QString &b) {
        QRegularExpressionMatch m = QRegularExpression("\\[(\\d+),(\\d+)\\]\\[(\\d+),(\\d+)\\]").match(b);
        return m.hasMatch() ? QRect(QPoint(m.captured(1).toInt(), m.captured(2).toInt()),
                                    QPoint(m.captured(3).toInt() - 1, m.captured(4).toInt() - 1))
                            : QRect();
    };
    auto stateOf = [](const QString &desc) {
        const QStringList parts = desc.toLower().split(QRegularExpression("[,，、:;\\s]+"), Qt::SkipEmptyParts);
        for (const QString &p : parts) {
            if (kOn.contains(p))
                return 1;
            if (kOff.contains(p))
                return 0;
        }
        return -1;
    };
    while (!rd.atEnd()) {
        rd.readNext();
        if (rd.isStartElement() && rd.name() == QLatin1String("node")) {
            const auto a = rd.attributes();
            Node n;
            n.desc = (a.value("content-desc").toString() + " " + a.value("text").toString()).trimmed();
            n.r = parseBounds(a.value("bounds").toString());
            n.clickable = a.value("clickable") == QLatin1String("true");
            n.checkable = a.value("checkable") == QLatin1String("true");
            n.checked = a.value("checked") == QLatin1String("true");
            stack << n;
            const QString low = n.desc.toLower();
            bool match = false;
            for (const QString &k : kNames)
                match = match || low.contains(k.toLower());
            if (!match || n.r.isEmpty())
                continue;
            // ô bấm được gần nhất (chính nó hoặc cha) → bấm vào giữa ô đó
            Node target = n;
            for (int i = stack.size() - 1; i >= 0; --i)
                if (stack[i].clickable && !stack[i].r.isEmpty()) {
                    target = stack[i];
                    break;
                }
            if (target.r.width() > 600 && target.r.height() > 600)
                target = n;                                   // cha là cả bảng → bấm vào chữ
            int st = stateOf(n.desc);
            if (st < 0)
                st = stateOf(target.desc);
            if (st < 0 && (target.checkable || n.checkable))
                st = (target.checked || n.checked) ? 1 : 0;
            const int score = (target.clickable ? 2 : 0) + (st >= 0 ? 1 : 0);
            if (score > bestScore) {
                bestScore = score;
                best = {true, target.r.center().x(), target.r.center().y(), st};
            }
        } else if (rd.isEndElement() && rd.name() == QLatin1String("node") && !stack.isEmpty()) {
            stack.removeLast();
        }
    }
    return best;
}

QString dumpUi(const QString &serial)
{
    for (int i = 0; i < 2; ++i) {
        const QString out = Adb::shell(serial, "uiautomator dump /sdcard/pw_torch.xml >/dev/null 2>&1; cat /sdcard/pw_torch.xml; rm -f /sdcard/pw_torch.xml", 20000);
        const int at = out.indexOf("<?xml");
        if (at >= 0)
            return out.mid(at);
        sleepS(0.8);
    }
    return QString();
}
}   // namespace

Outcome torch(const QString &serial, bool on)
{
    Adb::shell(serial, "input keyevent 224; cmd statusbar expand-settings", 10000);
    sleepS(1.2);
    QString xml = dumpUi(serial);
    TorchTile t = findTorchTile(xml);
    if (!t.found) {                                        // có máy lần đầu chỉ mở nửa bảng → mở lại lần nữa
        Adb::shell(serial, "cmd statusbar expand-settings", 10000);
        sleepS(1.0);
        xml = dumpUi(serial);
        t = findTorchTile(xml);
    }
    auto closePanel = [&] { Adb::shell(serial, "cmd statusbar collapse", 10000); };
    if (xml.isEmpty()) {
        closePanel();
        return {false, "không đọc được màn hình (uiautomator lỗi) — thử lại"};
    }
    if (!t.found) {
        closePanel();
        return {false, "không thấy ô Đèn pin trong bảng cài đặt nhanh — kéo ô Đèn pin lên trang đầu"};
    }
    if (t.state == (on ? 1 : 0)) {
        closePanel();
        return {true, on ? "đèn pin đã bật sẵn" : "đèn pin đã tắt sẵn"};
    }
    Adb::shell(serial, QString("input tap %1 %2").arg(t.x).arg(t.y), 10000);
    sleepS(1.0);
    const TorchTile after = findTorchTile(dumpUi(serial));
    closePanel();
    if (after.found && after.state >= 0) {
        if (after.state == (on ? 1 : 0))
            return {true, on ? "đã bật đèn pin" : "đã tắt đèn pin"};
        return {false, on ? "bấm rồi nhưng đèn pin vẫn tắt (camera đang bị app khác dùng?)" : "bấm rồi nhưng đèn pin vẫn bật"};
    }
    return {true, on ? "đã bấm bật đèn pin (không đọc được trạng thái)" : "đã bấm tắt đèn pin (không đọc được trạng thái)"};
}

} // namespace Tools
