// Tools.h — các việc làm trên máy (chạy ở luồng phụ, không đụng tới phần hình):
//   cài APK / xapk, gửi file, gỡ app, kiểm tra máy, khởi động lại, đọc màn hình (uiautomator),
//   điền proxy vào SocksDroid.
#pragma once
#include <QList>
#include <QMap>
#include <QPair>
#include <QRect>
#include <QSet>
#include <QString>
#include <QStringList>

#include <functional>
#include <optional>

using Outcome = QPair<bool, QString>;          // (thành công?, thông báo)
using LogFn = std::function<void(const QString &)>;

namespace Tools {

extern const QStringList kApkExts;             // .apk .xapk .apks .apkm
bool isApk(const QString &path);

Outcome installPackage(const QString &serial, const QString &path);
Outcome installSplit(const QString &serial, const QStringList &apks);   // các mảnh APK của 1 app → cài chung
Outcome pushPath(const QString &serial, const QString &local, QString remoteDir);
Outcome uninstall(const QString &serial, const QString &pkg);
QStringList userPackages(const QString &serial);
// Lấy app đã cài trên máy ra PC: 1 file .apk, hoặc .apks (zip gồm các mảnh apk + thư mục OBB) để cài sang máy khác.
// Thành công: second = đường dẫn file đã lưu.
Outcome exportApp(const QString &serial, const QString &pkg, const QString &outDir);

struct DiagInfo {
    int awake = -1;            // -1 không rõ, 0 tắt, 1 bật
    bool locked = false;
    QString app, size;
};
DiagInfo diagnose(const QString &serial);
Outcome wake(const QString &serial);
Outcome torch(const QString &serial, bool on);      // bật/tắt đèn pin qua ô cài đặt nhanh
// Khởi động lại 1 máy (thử nhiều cách), đợi lên lại. step() báo tiến trình.
Outcome reboot(const QString &serial, const LogFn &step);
bool waitBoot(const QString &serial, int timeoutSec);

// Màn hình: đọc / đồng bộ độ phân giải + mật độ điểm ảnh (dpi) + cỡ chữ
struct Display { int w = 0, h = 0, dpi = 0; double font = 1.0; };
Display readDisplay(const QString &serial);
Outcome setDisplay(const QString &serial, const Display &d, bool setFont);
Outcome resetDisplay(const QString &serial);
Outcome setNavButtons(const QString &serial);          // thanh điều hướng 3 nút (tắt cử chỉ vuốt)
// Các cài đặt làm giao diện khác nhau giữa máy (để so sánh): (tên, giá trị) theo thứ tự cố định
QList<QPair<QString, QString>> screenProfile(const QString &serial);

// App: danh sách app mở được (có biểu tượng) + mở app từ màn hình chính của app
QStringList launchableApps(const QString &serial);
Outcome launchApp(const QString &serial, const QString &pkg, bool fresh);
// đóng hết app (force-stop app tự cài + app đang có trong Gần đây), trừ màn hình chính / bàn phím / app mạng
extern const char *kDefaultKeepApps;
Outcome closeAllApps(const QString &serial, const QString &keepApps);
Outcome lockPortrait(const QString &serial);
void forcePortrait(const QString &serial);          // ép dọc kể cả app tự xoay theo cảm biến (Android 10+)
Outcome unlockRotation(const QString &serial);      // bỏ ép dọc (game / app cần xoay ngang)        // khoá dọc + kiểm tra lại, báo rõ nếu vẫn ngang (vì sao)

// Shell: bọc chuỗi trong nháy đơn an toàn
QString shQuote(const QString &s);

// ---------------------------------------------------------------- proxy
struct Proxy {
    QString type = "http";     // http | socks5 | socks4
    QString host;
    int port = 0;
    QString user, pass;
    QString raw;               // dạng chuẩn để lưu: ip:port[:user:pass], socks5:// / socks4:// phía trước nếu là SOCKS
    bool valid() const { return !host.isEmpty() && port > 0; }
};
std::optional<Proxy> parseProxy(const QString &line, const QString &defaultType = "http");
QString proxyRawAs(const Proxy &p, const QString &type);   // cùng proxy, đổi loại (http / socks5 / socks4)
QList<Proxy> loadProxyFile(const QString &path, int *bad = nullptr);
void saveProxyAssignment(const QString &serial, const QString &name, const Proxy &p);
bool consumeProxyLine(const QString &path, const Proxy &p, const QString &name);   // xoá dòng proxy đã điền khỏi file (chép sang *_dadung.txt)

// ---------------------------------------------------------------- đọc màn hình bằng uiautomator
struct UiNode {
    QMap<QString, QString> a;
    QRect box;                 // toạ độ thật trên màn hình
    QString text() const { return a.value("text").trimmed(); }
    QString cls() const { return a.value("class"); }
    QString rid() const { return a.value("resource-id"); }
    bool checked() const { return a.value("checked") == "true"; }
    QPoint center() const { return box.center(); }
};
using NodeOpt = std::optional<UiNode>;

class UiAuto
{
public:
    explicit UiAuto(const QString &serial, LogFn log = {});
    QString sh(const QString &cmd, int timeoutMs = 25000);
    QList<UiNode> dump();                                    // lỗi → ném std::runtime_error
    NodeOpt find(const QString &text = {}, const QString &cls = {}, const QString &rid = {},
                 const QSet<QString> &texts = {}) const;
    NodeOpt waitFor(const std::function<NodeOpt()> &fn, double timeoutSec = 10);
    bool waitUntil(const std::function<bool()> &fn, double timeoutSec = 10);
    NodeOpt waitStable(const std::function<NodeOpt()> &fn, double timeoutSec = 10);
    void tap(const UiNode &n);
    void scroll(bool towardBottom);
    NodeOpt findRow(const QString &text, int tries = 5);   // cuộn tìm (cả lên đầu lẫn xuống dưới)
    NodeOpt dialogEdit() const { return find({}, "EditText"); }
    void closeDialog();
    bool keyboardShown();
    void hideKeyboard();                                     // ẩn bàn phím (KHÔNG đóng hộp thoại)
    void setEditPref(const QString &title, const QString &value, bool secret = false, bool verifySummary = false,
                     int retries = 3);
    void setCheckboxRow(const QString &title, bool want, int retries = 3);
    NodeOpt rowCheckbox(const QString &title) const;
    void log(const QString &m) const { if (m_log) m_log(m); }
    const QList<UiNode> &nodes() const { return m_nodes; }
    QSize screenSize() const;

private:
    void clearEdit(UiNode edit, bool secret);
    QString m_serial;
    QList<UiNode> m_nodes;
    LogFn m_log;
    int m_multiOk = -1;        // máy xoá nhiều ký tự trong 1 lệnh được không (-1 chưa biết)
};

// Bật / tắt WiFi điện thoại, có KIỂM TRA LẠI. Samsung Android 9/10 hay bỏ qua "svc wifi" → tự mở
// Cài đặt > WiFi và gạt công tắc.
Outcome setPhoneWifi(const QString &serial, bool on);

// SocksDroid ĐÃ MỞ SẴN trên máy: điền proxy (và bật kết nối nếu start=true)
Outcome fillSocksDroid(const QString &serial, const Proxy &p, bool start, const LogFn &log);

} // namespace Tools
