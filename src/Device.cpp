#include "Device.h"
#include "Wifi.h"
#include "Adb.h"
#include "VideoDecoder.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFileInfo>
#include <QHash>
#include <QProcess>
#include <QRandomGenerator>
#include <QSettings>

#include <algorithm>
#include <climits>
#include <chrono>
#include <cstring>
#include <memory>
#include <stdexcept>

namespace {

const char *kServerVersion = "5.0.1";
const char *kDeviceServerPath = "/data/local/tmp/scrcpy-server.jar";
const quint64 kFlagSession = 1ULL << 63;
const quint64 kFlagConfig = 1ULL << 62;
enum { MSG_KEY = 0, MSG_TEXT = 1, MSG_TOUCH = 2, MSG_GET_CLIPBOARD = 8, MSG_SET_CLIPBOARD = 9, MSG_SET_DISPLAY_POWER = 10 };
enum { DEV_MSG_CLIPBOARD = 0, DEV_MSG_ACK_CLIPBOARD = 1, DEV_MSG_UHID = 2 };

std::atomic<bool> g_gpuAllowed{false};      // giải mã bằng card đồ hoạ: mặc định TẮT (driver lỗi có thể làm tắt app)

// Tối đa 3 máy mở phiên cùng lúc (10 máy cắm lại không làm nghẽn USB/adb).
// Vừa rớt hết máy cùng lúc (USB ngắt) → 2 phút sau đó mở TỪNG MÁY, cách nhau 1.5 giây, tránh rớt lặp lại.
std::mutex g_launchMtx;
std::condition_variable g_launchCv;
int g_launching = 0;
QHash<QString, qint64> g_launchSerials;      // máy đang mở phiên → lúc bắt đầu
QHash<QString, qint64> g_launchRecent;       // máy mở phiên xong / lỗi gần đây → lúc kết thúc

bool slowLaunch() { return QDateTime::currentMSecsSinceEpoch() - Adb::lastMassDropMs() < 120000; }

struct LaunchSlot {
    QString serial;
    explicit LaunchSlot(const QString &s) : serial(s)
    {
        std::unique_lock<std::mutex> l(g_launchMtx);
        while (!g_launchCv.wait_for(l, std::chrono::milliseconds(500), [] { return g_launching < (slowLaunch() ? 1 : 3); })) {
        }
        ++g_launching;
        g_launchSerials[serial] = QDateTime::currentMSecsSinceEpoch();
        if (slowLaunch()) {
            l.unlock();
            std::this_thread::sleep_for(std::chrono::milliseconds(1500));
        }
    }
    ~LaunchSlot()
    {
        {
            std::lock_guard<std::mutex> l(g_launchMtx);
            --g_launching;
            g_launchSerials.remove(serial);
            g_launchRecent[serial] = QDateTime::currentMSecsSinceEpoch();
        }
        g_launchCv.notify_all();
    }
};

// Báo kèm khi rớt hàng loạt: máy nào đang / vừa mở phiên (máy hay có mặt = nghi làm hub USB reset)
const bool g_dropInfoReg = (Adb::setDropInfo([] {
    std::lock_guard<std::mutex> l(g_launchMtx);
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    QStringList cur, rec;
    for (auto it = g_launchSerials.begin(); it != g_launchSerials.end(); ++it)
        cur << it.key();
    for (auto it = g_launchRecent.begin(); it != g_launchRecent.end(); ++it)
        if (now - it.value() < 5000 && !g_launchSerials.contains(it.key()))
            rec << it.key();
    cur.sort();
    rec.sort();
    return QString("Máy đang mở phiên lúc rớt: %1 · vừa mở xong/lỗi trong 5 giây trước: %2")
        .arg(cur.isEmpty() ? "(không)" : cur.join(", "), rec.isEmpty() ? "(không)" : rec.join(", "));
}), true);

void sleepMs(int ms) { std::this_thread::sleep_for(std::chrono::milliseconds(ms)); }
qint64 nowMs() { return QDateTime::currentMSecsSinceEpoch(); }

quint32 be32(const char *p)
{
    const auto *u = reinterpret_cast<const unsigned char *>(p);
    return (quint32(u[0]) << 24) | (quint32(u[1]) << 16) | (quint32(u[2]) << 8) | quint32(u[3]);
}
quint64 be64(const char *p) { return (quint64(be32(p)) << 32) | be32(p + 4); }

void put8(std::string &s, int v) { s.push_back(char(v & 0xFF)); }
void put16(std::string &s, int v) { put8(s, v >> 8); put8(s, v); }
void put32(std::string &s, qint64 v) { put16(s, int((v >> 16) & 0xFFFF)); put16(s, int(v & 0xFFFF)); }
void put64(std::string &s, qint64 v) { put32(s, (v >> 32) & 0xFFFFFFFF); put32(s, v & 0xFFFFFFFF); }

std::runtime_error err(const QString &m) { return std::runtime_error(m.toStdString()); }

} // namespace

void Device::setGpuAllowed(bool on) { g_gpuAllowed = on; }

std::atomic<Device *> Device::s_hot{nullptr};
std::atomic<long long> Device::s_hotUntil{0};

void Device::markHot(Device *d, int ms)
{
    s_hot = d;
    s_hotUntil = QDateTime::currentMSecsSinceEpoch() + ms;
}

Device::Device(const QString &serial_, int localPort, const Quality &q, QObject *parent)
    : QObject(parent), serial(serial_), m_localPort(localPort), m_quality(q)
{
    m_sendThread = std::thread([this] { senderLoop(); });
}

Device::~Device()
{
    stop();
    m_quit = true;
    m_qcv.notify_all();
    if (m_sendThread.joinable())
        m_sendThread.join();
    std::lock_guard<std::mutex> l(m_lastMtx);
    av_frame_free(&m_last);
    sws_freeContext(m_redrawSws);
    m_redrawSws = nullptr;
}

bool Device::swEncoderOn(const QString &serial)
{
    return QSettings("PhoneWall", "PhoneWall").value("sw_encoder/" + QString(serial).replace(':', '_'), false).toBool();
}

bool Device::hwOverlaysOffOn(const QString &serial)
{
    return QSettings("PhoneWall", "PhoneWall").value("hw_overlays_off/" + QString(serial).replace(':', '_'), false).toBool();
}

void Device::setHwOverlaysOff(const QString &serial, bool on)
{
    QSettings st("PhoneWall", "PhoneWall");
    const QString k = "hw_overlays_off/" + QString(serial).replace(':', '_');
    if (on)
        st.setValue(k, true);
    else
        st.remove(k);
}

QString Device::applyHwOverlays(const QString &serial, bool off)
{
    // giống bật "Tắt lớp phủ HW" trong Tùy chọn nhà phát triển (SurfaceFlinger 1008: 1 = tắt, 0 = bật lại)
    const QString out = Adb::shell(serial, QString("service call SurfaceFlinger 1008 i32 %1 >/dev/null 2>&1; "
                                                   "dumpsys SurfaceFlinger | grep -im1 'h/w composer'").arg(off ? 1 : 0), 15000);
    return out.trimmed().left(120);
}

void Device::setSwEncoder(const QString &serial, bool on)
{
    QSettings st("PhoneWall", "PhoneWall");
    const QString k = "sw_encoder/" + QString(serial).replace(':', '_');
    if (on)
        st.setValue(k, true);
    else
        st.remove(k);
}

void Device::redrawSharper()
{
    const int dw = dispW, dh = dispH;
    if (dw <= 0 || dh <= 0)
        return;
    const int ew = m_emitW, eh = m_emitH;
    if (ew > 0 && dw <= ew * 1.15 && dh <= eh * 1.15)
        return;                                         // khung đang vẽ đã đủ nét cho cỡ này
    std::lock_guard<std::mutex> l(m_lastMtx);
    if (!m_last || !m_last->width)
        return;
    if (ew > 0 && std::min(double(ew) / m_last->width, double(eh) / m_last->height) >= 1.0)
        return;                                         // khung trước đã là cỡ gốc rồi
    QImage img = VideoDecoder::scale(m_redrawSws, m_last, dw, dh);
    if (img.isNull())
        return;
    m_emitW = dw;
    m_emitH = dh;
    emit frame(img);
}

QString Device::model() const
{
    std::lock_guard<std::mutex> l(m_mtx);
    return m_model;
}

Quality Device::quality() const
{
    std::lock_guard<std::mutex> l(m_mtx);
    return m_quality;
}

bool Device::controlReady() const
{
    std::lock_guard<std::mutex> l(m_mtx);
    return m_ctrl != SOCK_INVALID && (vidW > 0 || frameW > 0);
}

void Device::start()
{
    if (m_thread.joinable()) {
        if (m_wanted)
            return;
        m_thread.join();
    }
    m_wanted = true;
    m_thread = std::thread([this] { mainLoop(); });
}

void Device::stop()
{
    m_wanted = false;
    closeSockets();
    if (m_thread.joinable())
        m_thread.join();
}

void Device::setPhase(const QString &p)
{
    std::lock_guard<std::mutex> l(m_mtx);
    m_phase = p;
}

QString Device::phase() const
{
    std::lock_guard<std::mutex> l(m_mtx);
    return m_phase;
}

void Device::kick()
{
    setPhase(QStringLiteral("đang nối lại"));
    m_kick = true;                                      // đang chờ máy → thử nối lại ngay
    m_restarting = true;
    closeSockets();
}

void Device::restart(const Quality &q)
{
    setPhase(QStringLiteral("đang đổi độ nét"));
    {
        std::lock_guard<std::mutex> l(m_mtx);
        m_quality = q;
    }
    m_restarting = true;
    closeSockets();
}

void Device::closeSockets()
{
    std::lock_guard<std::mutex> l(m_mtx);
    Net::shutdownSock(m_video);
    Net::shutdownSock(m_ctrl);
}

// ---------------------------------------------------------------- vòng đời
void Device::mainLoop()
{
    try {
        mainLoopInner();
    } catch (...) {                                     // không để lỗi lạ làm tắt cả chương trình
        emit status(QStringLiteral("Lỗi lạ - bấm Kết nối lại"));
    }
}

void Device::mainLoopInner()
{
    while (m_wanted) {
        QString lastErr;
        const long long dec0 = nDecoded;
        const bool sw = !aux && swEncoderOn(serial);
        try {
            launch();                                   // mở phiên + chạy tới khi rớt / đổi độ nét
        } catch (const std::exception &e) {
            lastErr = QString::fromStdString(e.what());
            if (m_wanted && !m_restarting)
                emit status(QStringLiteral("Lỗi: ") + lastErr);
        }
        if (sw) {
            if (nDecoded > dec0) {
                m_swFails = 0;
            } else if (m_wanted && !m_restarting && ++m_swFails >= 2) {
                setSwEncoder(serial, false);            // máy không có bộ mã hoá phần mềm → về lại phần cứng
                m_swFails = 0;
                emit logLine(QStringLiteral("bộ mã hoá phần mềm không chạy được trên máy này → tự về lại bộ mã hoá phần cứng"));
            }
        }
        cleanup();
        Adb::run(serial, {"forward", "--remove", QString("tcp:%1").arg(m_localPort)}, 5000);
        if (!m_wanted)
            break;
        if (m_restarting) {
            m_restarting = false;
            continue;
        }
        if (!lastErr.isEmpty())
            emit logLine(QStringLiteral("mất kết nối: ") + lastErr);
        // rớt → nối lại: đợi máy có trong adb, đợi Android khởi động xong
        emit status(QStringLiteral("Mất kết nối - đang nối lại..."));
        sleepMs(1000);
        bool shown = false;
        for (int waited = 0; m_wanted && !m_kick; ++waited) {
            if (Adb::listDevicesCached().contains(serial))
                break;
            // danh sách adb có thể trả rỗng tạm thời (adb server khởi động lại) → hỏi thẳng máy
            if (waited % 4 == 3 && Adb::run(serial, {"get-state"}, 8000).text().endsWith("device"))
                break;
            if (!shown) {
                if (Wifi::isWifiSerial(serial)) {
                    emit status(QStringLiteral("📶 Mất WiFi - đang tự nối lại..."));
                    setPhase(QStringLiteral("mất WiFi"));
                    emit logLine(QStringLiteral("mất kết nối WiFi - PhoneWall tự nối lại (máy khởi động lại thì cắm USB 1 lần)"));
                } else {
                    emit status(QStringLiteral("Máy đã rút - chờ cắm lại..."));
                    setPhase(QStringLiteral("adb không thấy máy"));
                    emit logLine(QStringLiteral("adb không thấy máy - chờ cắm lại (bấm Quét máy để thử nối lại ngay)"));
                }
                shown = true;
            }
            sleepMs(1000);
        }
        m_kick = false;
        shown = false;
        for (int i = 0; i < 60 && m_wanted && !m_kick; ++i) {
            if (Adb::shell(serial, "getprop sys.boot_completed", 6000).endsWith("1"))
                break;
            if (!shown) {
                emit status(QStringLiteral("Máy đang khởi động..."));
                setPhase(QStringLiteral("máy đang khởi động"));
                shown = true;
            }
            sleepMs(2000);
        }
    }
}

sock_t Device::connectServer(bool first, QProcess *proc)
{
    const qint64 deadline = nowMs() + 20000;
    while (nowMs() < deadline) {
        if (!m_wanted || m_restarting)
            throw err("đã dừng");
        if (proc->waitForFinished(0))
            throw err(QStringLiteral("scrcpy-server dừng (xem logs\\scrcpy_%1.log)").arg(QString(serial).replace(':', '_')));
        sock_t s = Net::connectLocal(m_localPort);
        if (s == SOCK_INVALID) {
            sleepMs(200);
            continue;
        }
        if (!first)
            return s;
        Net::setRecvTimeout(s, 5000);
        char dummy;
        if (Net::recvAll(s, &dummy, 1)) {                // byte giả = server đã sẵn sàng
            Net::setRecvTimeout(s, 0);
            return s;
        }
        Net::closeSock(s);
        sleepMs(200);
    }
    throw err(QStringLiteral("server không phản hồi"));
}

void Device::launch()
{
    m_flushed = false;
    emit status(QStringLiteral("Đang kết nối..."));
    setPhase(QStringLiteral("đang chờ lượt mở phiên"));
    vidW = 0;
    vidH = 0;
    std::unique_ptr<LaunchSlot> slot;                   // chỉ giữ suất lúc MỞ phiên
    if (!aux)
        slot = std::make_unique<LaunchSlot>(serial);          // luồng khung lớn được ưu tiên: không xếp hàng sau 40 máy
    setPhase(QStringLiteral("đang mở phiên"));
    const QString dir = QCoreApplication::applicationDirPath();
    const QString serverFile = dir + "/scrcpy-server";
    if (!QFileInfo::exists(serverFile))
        throw err(QStringLiteral("thiếu file scrcpy-server cạnh PhoneWall.exe"));
    // chỉ chép server khi máy chưa có / khác bản
    const QString remoteSize = Adb::shell(serial, QString("stat -c %s %1 2>/dev/null").arg(kDeviceServerPath), 10000);
    if (remoteSize != QString::number(QFileInfo(serverFile).size())) {
        Adb::Result r = Adb::run(serial, {"push", serverFile, kDeviceServerPath}, 60000);
        if (r.code != 0)
            throw err(QStringLiteral("push lỗi: ") + r.text().right(120));
    }
    const quint32 scid = QRandomGenerator::global()->bounded(1, 0x7FFFFFFF);
    const QString scidHex = QString("%1").arg(scid, 8, 16, QChar('0'));
    Adb::run(serial, {"forward", QString("tcp:%1").arg(m_localPort), "localabstract:scrcpy_" + scidHex}, 10000);
    const Quality q = quality();

    QProcess proc;
    Adb::hideWindow(proc);
    QDir().mkpath(dir + "/logs");
    proc.setStandardOutputFile(dir + QString("/logs/scrcpy_%1%2.log").arg(QString(serial).replace(':', '_'),
                                                                        aux ? "_khunglon" : ""));   // IP:5555 → Windows cấm dấu :
    proc.setProcessChannelMode(QProcess::MergedChannels);
    QStringList args = Adb::base(serial);
    args << "shell" << QString("CLASSPATH=%1").arg(kDeviceServerPath) << "app_process" << "/"
         << "com.genymobile.scrcpy.Server" << kServerVersion << "scid=" + scidHex << "tunnel_forward=true"
         << "audio=false" << "control=true" << "video_codec=h264" << QString("max_size=%1").arg(q.maxSize)
         << QString("video_bit_rate=%1").arg(q.bitrate) << QString("max_fps=%1").arg(q.fps) << "stay_awake=true"
         << "cleanup=true" << "log_level=info";
    if (!aux && hwOverlaysOffOn(serial))
        applyHwOverlays(serial, true);                 // mất sau khi khởi động lại máy → áp lại trước mỗi lần mở luồng
    if (!aux && swEncoderOn(serial)) {
        if (!m_sdk)
            m_sdk = Adb::shell(serial, "getprop ro.build.version.sdk", 8000).trimmed().toInt();
        // Android 10+ có c2.android.avc.encoder; máy cũ hơn dùng OMX.google.h264.encoder (đều là mã hoá bằng CPU)
        args << QString("video_encoder=%1").arg(m_sdk >= 29 ? "c2.android.avc.encoder" : "OMX.google.h264.encoder");
    }
    if (aux)
        args << "clipboard_autosync=false" << "power_on=false";   // không bật màn hình đang tắt (🌙), không đồng bộ clipboard
    else
        args << "clipboard_autosync=true";
    proc.start(Adb::exe(), args);
    if (!proc.waitForStarted(5000))
        throw err(QStringLiteral("không chạy được adb"));

    sock_t video = connectServer(true, &proc);
    sock_t ctrl = connectServer(false, &proc);
    {
        std::lock_guard<std::mutex> l(m_mtx);
        m_video = video;
        m_ctrl = ctrl;
    }
    m_ctrlThread = std::thread([this, ctrl] { ctrlReadLoop(ctrl); });

    char name[64];
    char codec[4];
    if (!Net::recvAll(video, name, 64) || !Net::recvAll(video, codec, 4))
        throw err(QStringLiteral("mất kết nối khi bắt đầu"));
    const QString model = QString::fromUtf8(name, int(strnlen(name, 64)));
    {
        std::lock_guard<std::mutex> l(m_mtx);
        m_model = model;
    }
    const quint32 codecId = be32(codec);
    if (codecId == 0 || codecId == 1)
        throw err(QStringLiteral("server tắt video / lỗi cấu hình"));
    emit status(QString("%1 (%2)").arg(model, serial));
    setPhase(QStringLiteral("đã kết nối nhưng chưa có hình"));
    slot.reset();                                       // mở xong → nhả suất cho máy khác

    // phiên đang chạy: giữ proc sống tới khi videoLoop kết thúc
    videoLoop();
    proc.kill();
    proc.waitForFinished(2000);
    throw err(QStringLiteral("mất kết nối"));
}

void Device::videoLoop()
{
    sock_t video;
    {
        std::lock_guard<std::mutex> l(m_mtx);
        video = m_video;
    }
    if (video == SOCK_INVALID)
        return;
    const Quality q = quality();
    VideoDecoder dec;
    const bool wantHw = g_gpuAllowed && (q.maxSize == 0 || q.maxSize >= 720);
    if (!dec.open(wantHw))
        throw err(QStringLiteral("không mở được bộ giải mã"));
    gpu = dec.usingHw();

    std::string config, buf;
    qint64 lastEmit = 0;
    // độ trễ hình: (lúc nhận − giờ chụp của máy); phần cố định (lệch đồng hồ) bỏ đi bằng mức thấp nhất 30 giây gần đây
    qint64 minOff = LLONG_MAX, winMin = LLONG_MAX, winStart = nowMs();
    char hdr[12];
    while (m_wanted && !m_restarting) {
        if (!Net::recvAll(video, hdr, 12))
            return;
        const quint64 ptsFlags = be64(hdr);
        const quint32 size = be32(hdr + 8);
        if (ptsFlags & kFlagSession) {                  // kích thước màn hình mới (xoay máy...)
            minOff = winMin = LLONG_MAX;                // phiên mã hoá mới → mốc giờ mới
            vidW = int(be32(hdr + 4));
            vidH = int(be32(hdr + 8));
            setPhase(QStringLiteral("đang chạy"));
            if (screenOff)                              // phiên mới (đổi nét / nối lại) bật màn lại → tắt lần nữa
                sendDisplayPower();
            if (!m_flushed) {
                m_flushed = true;
                std::thread([this] { flushPending(); }).detach();   // gửi bù thao tác lúc đang mở phiên
            }
            continue;
        }
        if (size > 32 * 1024 * 1024)
            return;
        buf.resize(size);
        if (size && !Net::recvAll(video, &buf[0], int(size)))
            return;
        if (ptsFlags & kFlagConfig) {                   // SPS/PPS
            config = buf;
            continue;
        }
        {
            const qint64 now = nowMs();
            const qint64 off = now - qint64((ptsFlags & (kFlagConfig - 1)) / 1000);
            winMin = std::min(winMin, off);
            minOff = std::min(minOff, off);
            if (now - winStart > 30000) {               // mốc trượt theo 30 giây (đồng hồ máy/PC lệch dần)
                minOff = winMin;
                winMin = LLONG_MAX;
                winStart = now;
            }
            const int lag = int(std::clamp<qint64>(off - minOff, 0, 60000));
            const int old = videoLagMs;
            videoLagMs = old < 0 ? lag : (old * 8 + lag * 2) / 10;
            const long long tap = tapSentMs;
            if (tap > 0) {                              // khung đầu tiên sau khi nhả chạm
                tapSentMs = 0;
                if (now - tap < 5000) {
                    const int r = int(now - tap), o = respMs;
                    respMs = o < 0 ? r : (o * 6 + r * 4) / 10;
                }
            }
        }
        if (!config.empty()) {
            buf.insert(0, config);
            config.clear();
        }
        const bool ok = dec.decode(reinterpret_cast<const uint8_t *>(buf.data()), int(buf.size()), [&](AVFrame *f) {
            ++nDecoded;
            frameW = f->width;
            frameH = f->height;
            {
                std::lock_guard<std::mutex> l(m_lastMtx);       // giữ khung gốc (chỉ tăng tham chiếu, không chép)
                if (!m_last)
                    m_last = av_frame_alloc();
                if (m_last) {
                    av_frame_unref(m_last);
                    av_frame_ref(m_last, f);
                }
            }
            const int dw = dispW, dh = dispH;
            if (dw <= 0 || dh <= 0)
                return;                                 // máy đang ẩn: chỉ giải mã
            const qint64 t = nowMs();
            if (frameBusy && t - lastEmit < 500)
                return;                                 // giao diện chưa vẽ kịp → bỏ khung (không dồn trễ)
            if (!aux && s_hot.load() != this && t < s_hotUntil.load() && t - lastEmit < 600)
                return;                                 // đang điều khiển máy khác → ô này vẽ thưa, nhường giao diện
            QImage img = dec.toImage(f, dw, dh);
            if (img.isNull())
                return;
            frameBusy = true;
            lastEmit = t;
            ++nShown;
            m_emitW = dw;
            m_emitH = dh;
            emit frame(img);
        });
        if (!ok && dec.usingHw()) {                     // GPU lỗi → tắt GPU, mở lại phiên bằng CPU
            g_gpuAllowed = false;
            m_restarting = true;
            return;
        }
    }
}

void Device::cleanup()
{
    {
        std::lock_guard<std::mutex> l(m_mtx);
        Net::shutdownSock(m_video);
        Net::shutdownSock(m_ctrl);
    }
    if (m_ctrlThread.joinable())
        m_ctrlThread.join();
    std::lock_guard<std::mutex> l(m_mtx);
    Net::closeSock(m_video);
    Net::closeSock(m_ctrl);
    m_video = m_ctrl = SOCK_INVALID;
    std::lock_guard<std::mutex> lq(m_qmtx);
    m_queue.clear();                                    // bỏ thao tác cũ, không gửi nhầm sang phiên mới
}

// ---------------------------------------------------------------- điều khiển
void Device::ctrlReadLoop(sock_t s)
{
    char t;
    while (Net::recvAll(s, &t, 1)) {
        if (t == DEV_MSG_CLIPBOARD) {
            char n4[4];
            if (!Net::recvAll(s, n4, 4))
                return;
            quint32 n = be32(n4);
            if (n > 16 * 1024 * 1024)
                return;
            std::string text(n, '\0');
            if (n && !Net::recvAll(s, &text[0], int(n)))
                return;
            emit clipboard(QString::fromUtf8(text.data(), int(text.size())));
        } else if (t == DEV_MSG_ACK_CLIPBOARD) {
            char b[8];
            if (!Net::recvAll(s, b, 8))
                return;
        } else if (t == DEV_MSG_UHID) {
            char b[4];
            if (!Net::recvAll(s, b, 4))
                return;
            int n = (quint8(b[2]) << 8) | quint8(b[3]);
            std::string skip(n, '\0');
            if (n && !Net::recvAll(s, &skip[0], n))
                return;
        } else {
            return;
        }
    }
}

void Device::senderLoop()
{
    while (true) {
        QItem it;
        {
            std::unique_lock<std::mutex> l(m_qmtx);
            m_qcv.wait(l, [this] { return m_quit || !m_queue.empty(); });
            if (m_quit)
                return;
            it = std::move(m_queue.front());
            m_queue.pop_front();
        }
        sock_t s;
        {
            std::lock_guard<std::mutex> l(m_mtx);
            s = m_ctrl;
        }
        if (s == SOCK_INVALID)
            continue;
        if (!Net::sendAll(s, it.d.data(), int(it.d.size()))) {
            emit inputDropped(QStringLiteral("lỗi gửi lệnh - đang mất kết nối"));
            continue;
        }
        const long long now = nowMs();
        const int lag = int(std::min<long long>(now - it.t, 60000));
        const int old = sendLagMs;
        sendLagMs = old < 0 ? lag : (old * 7 + lag * 3) / 10;      // trung bình trượt
        if (it.tap)
            tapSentMs = now;
    }
}

void Device::send(std::string data, bool droppable, bool tap)
{
    std::lock_guard<std::mutex> l(m_qmtx);
    if (droppable && m_queue.size() > 30)
        return;                                         // máy chậm: bỏ bớt điểm kéo, giữ chạm/nhả
    m_queue.push_back({std::move(data), nowMs(), tap});
    m_qcv.notify_one();
}

bool Device::queueInput(const PendingInput &p)
{
    if (!m_wanted)
        return false;
    std::lock_guard<std::mutex> l(m_pendMtx);
    if (p.kind == 0 && p.action == ACTION_MOVE && !m_pending.empty() && m_pending.back().kind == 0 &&
        m_pending.back().action == ACTION_MOVE) {
        m_pending.back() = p;                           // chỉ giữ điểm kéo mới nhất
        return true;
    }
    if (m_pending.size() >= 300)
        return false;
    m_pending.push_back(p);
    return true;
}

void Device::flushPending()
{
    std::vector<PendingInput> items;
    {
        std::lock_guard<std::mutex> l(m_pendMtx);
        items.swap(m_pending);
    }
    if (items.empty())
        return;
    const long long now = QDateTime::currentMSecsSinceEpoch();
    if (now - items.back().t > 4000)
        return;                                         // quá cũ (máy rớt lâu) → bỏ, tránh bấm nhầm
    for (const PendingInput &p : items) {
        if (p.kind == 0)
            touch(p.action, p.nx, p.ny);
        else
            key(p.code, p.meta);
        if (p.kind == 0 && p.action != ACTION_MOVE)
            std::this_thread::sleep_for(std::chrono::milliseconds(15));
    }
}

void Device::touch(int action, double nx, double ny)
{
    int w = vidW, h = vidH;
    if (!w) {
        w = frameW;
        h = frameH;
    }
    bool ready;
    {
        std::lock_guard<std::mutex> l(m_mtx);
        ready = m_ctrl != SOCK_INVALID;
    }
    lastInputMs = QDateTime::currentMSecsSinceEpoch();
    if (!w || !h || !ready) {
        if (queueInput({0, action, 0, 0, nx, ny, lastInputMs}))
            return;                                     // gửi bù khi phiên mở xong
        if (action == ACTION_DOWN)
            emit inputDropped(m_wanted ? QStringLiteral("chưa kết nối xong (%1)").arg(phase()) : QStringLiteral("đã ngắt kết nối"));
        return;
    }
    const int x = std::clamp(int(nx * w), 0, w - 1);
    const int y = std::clamp(int(ny * h), 0, h - 1);
    std::string m;
    put8(m, MSG_TOUCH);
    put8(m, action);
    put64(m, -2);                                       // POINTER_FINGER
    put32(m, x);
    put32(m, y);
    put16(m, w);
    put16(m, h);
    put16(m, action == ACTION_UP ? 0 : 0xFFFF);
    put32(m, 0);
    put32(m, 0);
    send(std::move(m), action == ACTION_MOVE, action == ACTION_UP);
}

void Device::key(int keycode, int meta)
{
    lastInputMs = QDateTime::currentMSecsSinceEpoch();
    bool ready;
    {
        std::lock_guard<std::mutex> l(m_mtx);
        ready = m_ctrl != SOCK_INVALID;
    }
    // Không giữ m_mtx khi gọi phase()/emit: slot (MainWindow) gọi lại model() → khoá m_mtx lần 2 → crash.
    if (!ready) {
        if (!queueInput({1, 0, keycode, meta, 0, 0, lastInputMs}))
            emit inputDropped(QStringLiteral("chưa kết nối xong (%1)").arg(phase()));
        return;
    }
    for (int action : {ACTION_DOWN, ACTION_UP}) {
        std::string m;
        put8(m, MSG_KEY);
        put8(m, action);
        put32(m, keycode);
        put32(m, 0);
        put32(m, meta);
        send(std::move(m), false, action == ACTION_UP);
    }
}

void Device::text(const QString &s)
{
    const QByteArray b = s.toUtf8();
    std::string m;
    put8(m, MSG_TEXT);
    put32(m, b.size());
    m.append(b.constData(), size_t(b.size()));
    send(std::move(m));
}

void Device::setClipboard(const QString &s, bool paste)
{
    const QByteArray b = s.toUtf8();
    std::string m;
    put8(m, MSG_SET_CLIPBOARD);
    put64(m, ++m_clipSeq);
    put8(m, paste ? 1 : 0);
    put32(m, b.size());
    m.append(b.constData(), size_t(b.size()));
    send(std::move(m));
}

void Device::setScreenOff(bool off)
{
    screenOff = off;
    if (controlReady())
        sendDisplayPower();
}

void Device::sendDisplayPower()
{
    std::string m;
    put8(m, MSG_SET_DISPLAY_POWER);
    put8(m, screenOff ? 0 : 1);
    send(std::move(m));
}

void Device::getClipboard(int copyKey)
{
    std::string m;
    put8(m, MSG_GET_CLIPBOARD);
    put8(m, copyKey);
    send(std::move(m));
}
