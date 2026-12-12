// Device.h — 1 điện thoại: chạy scrcpy-server, nhận + giải mã hình (luồng riêng), gửi điều khiển.
#pragma once
#include "Net.h"

#include <QImage>
#include <QObject>
#include <QString>

#include <atomic>
#include <condition_variable>
#include <deque>
#include <mutex>
#include <string>
#include <thread>
#include <vector>

struct Quality {
    int maxSize = 480;      // cạnh dài tối đa (0 = gốc)
    int bitrate = 800000;
    int fps = 15;
    bool operator==(const Quality &o) const { return maxSize == o.maxSize && bitrate == o.bitrate && fps == o.fps; }
    bool operator!=(const Quality &o) const { return !(*this == o); }
};

// Android
enum { ACTION_DOWN = 0, ACTION_UP = 1, ACTION_MOVE = 2 };
enum {
    KEY_HOME = 3, KEY_BACK = 4, KEY_RECENTS = 187, KEY_POWER = 26, KEY_VOL_UP = 24, KEY_VOL_DOWN = 25,
    KEY_ENTER = 66, KEY_DEL = 67, KEY_FDEL = 112, KEY_LEFT = 21, KEY_RIGHT = 22, KEY_UP = 19, KEY_DOWN = 20,
    KEY_TAB = 61, KEY_A = 29
};
enum { COPY_KEY_COPY = 1, COPY_KEY_CUT = 2 };

class Device : public QObject
{
    Q_OBJECT
public:
    Device(const QString &serial, int localPort, const Quality &q, QObject *parent = nullptr);
    ~Device() override;

    const QString serial;
    static void setGpuAllowed(bool on);          // bật giải mã bằng card đồ hoạ (mặc định tắt)
    QString model() const;

    void start();
    void stop();                                 // dừng hẳn (đợi luồng kết thúc)
    void restart(const Quality &q);
    void kick();
    QString phase() const;                       // đang ở bước nào (để báo lỗi rõ hơn)                                 // nối lại ngay (bỏ qua chờ)              // đổi độ nét: đóng phiên, tự mở lại
    Quality quality() const;
    bool wanted() const { return m_wanted; }
    bool controlReady() const;

    // điều khiển (gọi từ giao diện)
    void touch(int action, double nx, double ny);
    void key(int keycode, int meta = 0);
    void text(const QString &s);
    void setClipboard(const QString &s, bool paste);
    void getClipboard(int copyKey);
    // tắt màn hình điện thoại nhưng vẫn xem / điều khiển trên PC (đỡ tốn pin, đỡ nóng)
    void setScreenOff(bool off);
    std::atomic<bool> screenOff{false};
    // luồng PHỤ chỉ để xem nét ở khung lớn (không đụng màn hình / clipboard của máy, không dùng để điều khiển)
    bool aux = false;
    // Đang điều khiển 1 máy → các ô khác vẽ thưa lại (1-2 hình/giây) để PC dồn sức cho máy đang bấm
    static std::atomic<Device *> s_hot;
    static std::atomic<long long> s_hotUntil;
    static void markHot(Device *d, int ms);

    // giao diện báo cỡ cần vẽ (0 = đang ẩn → không chuyển đổi hình)
    std::atomic<int> dispW{320}, dispH{640};
    std::atomic<bool> frameBusy{false};          // giao diện chưa vẽ xong khung trước → bỏ khung mới
    std::atomic<long long> nDecoded{0}, nShown{0};
    std::atomic<bool> gpu{false};
    std::atomic<int> vidW{0}, vidH{0};           // kích thước server báo (bắt buộc dùng khi gửi chạm)
    std::atomic<int> frameW{0}, frameH{0};
    std::atomic<long long> lastInputMs{0};
    // Đo độ trễ (bảng "📊 Độ trễ các máy"); -1 = chưa có số đo
    std::atomic<int> sendLagMs{-1};              // bấm trên PC → lệnh ra khỏi PC (dồn hàng / USB chậm)
    std::atomic<int> videoLagMs{-1};             // hình đang chậm hơn mức nhanh nhất của chính máy này bao nhiêu
    std::atomic<int> respMs{-1};                 // nhả chạm → khung hình mới đầu tiên về tới PC
    std::atomic<long long> tapSentMs{0};
    void resetLatency() { sendLagMs = -1; videoLagMs = -1; respMs = -1; tapSentMs = 0; }       // lần cuối được chạm/bấm (để không đổi nét giữa lúc đang thao tác)

    // Giao diện vừa phóng to ô của máy (lên khung lớn): vẽ lại NGAY khung gốc cuối cùng ở cỡ mới.
    // Màn hình điện thoại đứng yên thì scrcpy không gửi khung mới → không vẽ lại thì khung lớn bị mờ (ảnh ô nhỏ phóng to).
    void redrawSharper();
    // Bộ mã hoá hình PHẦN MỀM cho riêng máy này (máy Samsung chạy game: bộ mã hoá phần cứng gửi khung cũ /
    // nhấp nháy / chỉ thấy hình nền). Lưu theo máy; bật/tắt có hiệu lực khi mở lại phiên.
    static bool swEncoderOn(const QString &serial);
    static void setSwEncoder(const QString &serial, bool on);
    // tắt lớp phủ phần cứng (HW overlays): sửa hình chớp đen / chỉ thấy hình nền khi chơi game. Mất khi khởi động lại máy → áp lại mỗi lần mở luồng
    static bool hwOverlaysOffOn(const QString &serial);
    static void setHwOverlaysOff(const QString &serial, bool on);
    static QString applyHwOverlays(const QString &serial, bool off);   // chạy ngay trên máy, trả về trạng thái đọc lại

signals:
    void frame(const QImage &img);
    void status(const QString &text);
    void clipboard(const QString &text);
    void inputDropped(const QString &reason);
    void logLine(const QString &text);

private:
    void mainLoop();
    void mainLoopInner();
    void launch();
    void videoLoop();
    void ctrlReadLoop(sock_t s);
    void senderLoop();
    void cleanup();
    void setPhase(const QString &p);
    void closeSockets();
    void send(std::string data, bool droppable = false, bool tap = false);
    sock_t connectServer(bool first, class QProcess *proc);

    std::mutex m_lastMtx;                        // khung gốc cuối cùng (chưa thu nhỏ) để vẽ lại khi phóng to
    struct AVFrame *m_last = nullptr;
    struct SwsContext *m_redrawSws = nullptr;
    std::atomic<int> m_emitW{0}, m_emitH{0};     // cỡ đã dùng để thu nhỏ khung vừa vẽ
    int m_swFails = 0;                           // bộ mã hoá phần mềm mở không ra hình (máy không có) → tự tắt
    int m_sdk = 0;
    int m_localPort;
    mutable std::mutex m_mtx;                    // bảo vệ m_quality, m_model, socket
    Quality m_quality;
    QString m_model;
    QString m_phase;
    std::atomic<bool> m_wanted{false};
    std::atomic<bool> m_restarting{false};
    std::atomic<bool> m_kick{false};
    // thao tác đến lúc đang mở lại phiên (đổi nét / nối lại): giữ lại, gửi bù khi xong
    struct PendingInput { int kind, action, code, meta; double nx, ny; long long t; };
    std::vector<PendingInput> m_pending;
    std::mutex m_pendMtx;
    std::atomic<bool> m_flushed{false};
    bool queueInput(const PendingInput &p);
    void flushPending();
    void sendDisplayPower();
    std::atomic<bool> m_quit{false};
    sock_t m_video = SOCK_INVALID;
    sock_t m_ctrl = SOCK_INVALID;
    std::thread m_thread, m_ctrlThread, m_sendThread;

    std::mutex m_qmtx;
    std::condition_variable m_qcv;
    struct QItem { std::string d; long long t; bool tap; };   // t = lúc xếp hàng, tap = nhả chạm / nhả phím
    std::deque<QItem> m_queue;
    long long m_clipSeq = 0;
};
