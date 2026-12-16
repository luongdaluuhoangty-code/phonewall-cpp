// MainWindow.h — giao diện PhoneWall: lưới máy, khung máy to, nhóm, đồng bộ, đo hiệu năng.
#pragma once
class QAction;
#include <QSet>
#include "Device.h"
#include "Store.h"
#include "Tools.h"

#include <QCheckBox>
#include <QComboBox>
#include <QFrame>
#include <QHash>
#include <QImage>
#include <QLabel>
#include <QMainWindow>
#include <QPlainTextEdit>
#include <QPointer>
#include <QScrollArea>
#include <QSlider>
#include <QSpinBox>
#include <QSplitter>
#include <QWidget>

#include <atomic>
#include <functional>
#include <thread>

class MainWindow;
class QGridLayout;
class UsbNet;
class QMenu;
class NetWindow;

// Vẽ màn hình 1 máy + nhận chuột/bàn phím
class ScreenView : public QWidget
{
    Q_OBJECT
public:
    ScreenView(Device *d, MainWindow *w, QSize minSize, QWidget *parent = nullptr);
    Device *device() const { return m_dev; }
    void setFixedWidthMode(int w);              // ô nhỏ: rộng cố định, cao theo tỉ lệ máy
    QImage image() const { return m_img; }
    void setImage(const QImage &img) { m_img = img; update(); }
    void setAuxSource(Device *aux);              // khung lớn: hình nét lấy từ luồng phụ, chạm vẫn gửi máy chính
    bool auxLive() const { return m_auxLive && m_aux; }
signals:
    void resized();
public slots:
    void onFrame(const QImage &img);
    void onAuxFrame(const QImage &img);
protected:
    void paintEvent(QPaintEvent *) override;
    void mousePressEvent(QMouseEvent *e) override;
    void mouseMoveEvent(QMouseEvent *e) override;
    void mouseReleaseEvent(QMouseEvent *e) override;
    void keyPressEvent(QKeyEvent *e) override;
private:
    QRect target() const;
    bool norm(const QPointF &p, double &nx, double &ny) const;
    void applySize(bool force = false);
    double aspect() const;
    Device *m_dev;
    MainWindow *m_wall;
    QPointer<Device> m_aux;
    bool m_auxLive = false;
    QImage m_img;
    int m_fixedW = 0;
    double m_ratio = 0;
    bool m_noTouch = false;                      // lần bấm này chỉ để chọn máy (ô nhỏ tắt cảm ứng)
};

class Tile : public QFrame
{
    Q_OBJECT
public:
    Tile(Device *d, MainWindow *w);
    Device *device;
    ScreenView *view;
    QCheckBox *check;
    QLabel *num, *groupLbl, *title;
    void setIndex(int i);
    void setGroup(const QString &name, const QString &color);
    void setActive(bool on);
    void flashWarn();
    void refreshTitle();
    void setNet(const QString &code, const QString &text);
    QString statusText;
protected:
    void dragEnterEvent(QDragEnterEvent *e) override;
    void dragLeaveEvent(QDragLeaveEvent *e) override;
    void dropEvent(QDropEvent *e) override;
private:
    void fit();
    MainWindow *m_wall;
    QLabel *m_netLbl;
    QString m_netState;
};

class FocusPanel : public QFrame
{
    Q_OBJECT
public:
    explicit FocusPanel(MainWindow *w);
    void setDevice(Device *d, const QImage &first);
    Device *device() const { return m_dev; }
    ScreenView *view() const { return m_view; }
    void refreshTitle();
protected:
    void dragEnterEvent(QDragEnterEvent *e) override;
    void dropEvent(QDropEvent *e) override;
private:
    MainWindow *m_wall;
    Device *m_dev = nullptr;
    ScreenView *m_view = nullptr;
    QLabel *m_title, *m_hint;
    class QVBoxLayout *m_holder;
};

class BigWindow : public QWidget
{
    Q_OBJECT
public:
    BigWindow(Device *d, MainWindow *w);
    Device *device;
    ScreenView *view;
    void refreshTitle();
protected:
    void dragEnterEvent(QDragEnterEvent *e) override;
    void dropEvent(QDropEvent *e) override;
private:
    MainWindow *m_wall;
};

class MainWindow : public QMainWindow
{
    Q_OBJECT
public:
    MainWindow();
    ~MainWindow() override;

    // phát lệnh (đồng bộ)
    QList<Device *> targets(Device *source) const;
    void dispatchTouch(Device *src, int action, double nx, double ny);
    void dispatchKey(Device *src, int keycode, int meta = 0);
    void dispatchText(Device *src, const QString &text);
    bool handleKey(QKeyEvent *e, Device *dev);
    void setActive(Device *d);
    void openBig(Device *d);
    void renameDevice(Device *d);
    void wifiEnableOn(const QList<Device *> &devs);
    void wifiDisableOn(const QList<Device *> &devs);
    void phoneWifi(const QList<Device *> &devs, bool on);
    QString label(Device *d) const;
    void log(const QString &msg);
    Device *active() const { return m_active; }

    // dùng chung cho các hộp thoại / công cụ
    using Job = std::function<Outcome(Device *)>;
    using DoneFn = std::function<void(Device *, Outcome)>;
    using FinishFn = std::function<void(int ok, int total, const QString &summary)>;   // chạy xong tất cả
    void runBatch(const QString &title, const QList<Device *> &devs, Job job, int parallel = 4, DoneFn onDone = {},
                  double delaySec = 0, FinishFn onFinish = {});
    void logAsync(const QString &msg);              // gọi được từ mọi luồng
    Device *device(const QString &serial) const { return m_devices.value(serial); }
    QStringList serials() const;
    bool isTicked(const QString &serial) const;
    bool tileTouchOn() const;
    void addVideoFixActions(QMenu *m, Device *d);
    void latencyDialog();
    void torchOn(const QList<Device *> &devs, bool on);
    void hwOverlays(const QList<Device *> &devs, bool off);
    void checkSyncResponse(Device *src, const QList<Device *> &devs);   // tắt/bật lớp phủ HW (sửa chớp đen khi chơi game)   // bật/tắt đèn pin                         // bảng độ trễ: máy nào click chậm hơn
    UsbNet *usbNet() const { return m_net; }
    bool netAuto() const { return m_netAuto; }
    void setNetAuto(bool on);
    void rebootDevices(QList<Device *> devs);
    void handleDrop(Device *source, const QStringList &paths);

signals:
    void hotplug();
    void logLine(const QString &msg);

protected:
    bool eventFilter(QObject *o, QEvent *e) override;
    void closeEvent(QCloseEvent *e) override;
    void dragEnterEvent(QDragEnterEvent *e) override;
    void dropEvent(QDropEvent *e) override;

private slots:
    void refresh();
    void relayout();
    void updateDisplaySizes();
    void updateStats();
    void onInputDropped(Device *d, const QString &reason);

private:
    void buildUi();
    void applyScan(const QStringList &serials);
    Quality startQuality(int nTotal) const;
    int autoCols() const;
    void checkAll(bool v);
    // nhóm
    void reloadGroupCombo(const QString &select = {});
    void groupSelected();
    QString currentGroup() const;
    QString groupOf(const QString &serial) const;
    QString groupColor(const QString &name) const;
    void createGroup();
    void updateGroup();
    void deleteGroup();
    QStringList checkedSerials() const;
    void pasteToPhone();
    void copyFromPhone(int key);
    void refreshNames();
    // công cụ (đợt 1)
    QList<Device *> pickTargets(Device *source, const QString &what);
    QList<Device *> tickedDevices();
    void installApks(Device *source, const QStringList &files);
    void pushPaths(Device *source, const QStringList &paths);
    QString askRemoteDir(const QStringList &paths);
    void uninstallDialog();
    void exportAppDialog();
    void applyAutoDisplay(const QString &serial);
    void proxyDialog();
    void checkDevices();
    void wakeDevices();
    void reconnectBad();
    void syncDisplayDialog();
    void launchAppDialog();
    void compareScreens();
    // Mạng USB
    void openNetWindow();
    void updateNetBadges();
    void netStartup();
    // WiFi (adb tcpip)
    void wifiEnable();
    void wifiAddByIp();
    void wifiDisable();
    void wifiLoop();
    void removeDevice(const QString &serial);
    QString gkey(const QString &serial) const;      // serial dùng cho nhóm (máy WiFi → serial USB)
    // Click theo nút
    void flushGesture();
    void smartTap(Device *src, const QList<Device *> &devs, double nx, double ny);
    struct TouchEv { int action; double nx, ny; };
    struct Gesture {
        bool active = false, decided = false;
        int id = 0;
        Device *src = nullptr;
        QList<Device *> devs;
        QList<TouchEv> buf;
        double x0 = 0, y0 = 0;
    } m_gest;
    int m_gestSeq = 0;
    QCheckBox *m_smart = nullptr;
    QAction *m_autoScreenOff = nullptr;
    Device *m_focusAux = nullptr;              // luồng phụ nét cao cho máy ở khung lớn
    qint64 m_focusAuxSince = 0;
    qint64 m_auxOffUntil = 0;                  // luồng phụ không lên được → tạm dùng cách cũ (nâng nét máy chính)
    void setFocusAux(Device *d);
    void stopFocusAux();
    void setScreensOff(const QList<Device *> &devs, bool off);
    void closeAllDialog();
    void exportAccounts();
    void logTouch(Device *src, int action, double nx, double ny);
    void writeOrderFile(const QStringList &keys);
    QByteArray m_lastOrder;
    void writeDisplayInfo();
    QByteArray m_lastDisp;
    qint64 m_lastDispMs = 0;
    void installApksOn(const QList<Device *> &devs, const QStringList &files);
    void pushPathsOn(const QList<Device *> &devs, const QStringList &paths, const QString &remote);

    QHash<QString, Device *> m_devices;
    QHash<QString, Tile *> m_tiles;
    QList<QPointer<BigWindow>> m_bigs;
    Device *m_active = nullptr;
    Groups::List m_groups;

    QCheckBox *m_sync, *m_onlyGroup, *m_focusOn, *m_tileTouch;
    QComboBox *m_quality, *m_groupCombo;
    QSlider *m_size;
    QSpinBox *m_cols;
    QWidget *m_gridHost;
    QGridLayout *m_grid;
    QScrollArea *m_scroll;
    QSplitter *m_splitter;
    FocusPanel *m_focus;
    QPlainTextEdit *m_log;
    QLabel *m_stats;
    int m_lastCols = -1;
    int m_nextPort = 27200;

    QHash<QString, QPair<Quality, qint64>> m_autoSince;
    QHash<QString, qint64> m_dropWarned;
    QHash<QString, qint64> m_syncWarned;             // đã cảnh báo 'không phản ứng khi bấm đồng bộ'
    qint64 m_statsT = 0;
    long long m_statsDec = 0, m_statsShown = 0;

    std::atomic<bool> m_quit{false};
    std::thread m_hotplugThread;
    std::thread m_netThread;
    std::thread m_wifiThread;
    QSet<QString> m_removing;
    UsbNet *m_net = nullptr;
    QPointer<NetWindow> m_netWindow;
    std::atomic<bool> m_netAuto{true};
    std::atomic<int> m_batchRunning{0};
    std::atomic<bool> m_scanning{false};
};
