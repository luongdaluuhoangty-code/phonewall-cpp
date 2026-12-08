// Adb.h — gọi adb.exe (cùng adb với toolclick/bản Python), dùng MỘT adb server chung ở cổng 5037.
#pragma once
#include <QByteArray>
#include <QString>
#include <QStringList>
#include <functional>

class QProcess;

namespace Adb {

struct Result {
    int code = -1;
    QByteArray out;
    QByteArray err;
    QString text() const { return QString::fromUtf8(out + err).trimmed(); }
};

QString exe();                                    // đường dẫn adb.exe đang dùng
QStringList base(const QString &serial);          // [-P cổng] -s serial
void hideWindow(QProcess &p);                     // không bật cửa sổ đen
Result run(const QString &serial, const QStringList &args, int timeoutMs = 20000);
QString shell(const QString &serial, const QString &cmd, int timeoutMs = 20000);
QStringList listDevices();                        // quét server chung 5037 (một adb server duy nhất)
QStringList listDevicesCached(int maxAgeMs = 1500);
int portOf(const QString &serial);
void setLogger(std::function<void(const QString &)> fn);   // báo lên khung log của PhoneWall
qint64 lastMassDropMs();                          // lúc gần nhất mất hết máy cùng lúc (adb server khởi động lại)
QString versionInfo();
void setDropInfo(std::function<QString()> fn);    // thông tin kèm khi rớt hàng loạt (máy đang mở phiên)                            // "đường dẫn · Version x.y.z"

} // namespace Adb
