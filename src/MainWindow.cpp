#include "MainWindow.h"
#include "Adb.h"
#include "Dialogs.h"
#include "UsbNet.h"
#include "Wifi.h"
#include "SmartClick.h"
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QSaveFile>

#include <QAction>
#include <QApplication>
#include <QClipboard>
#include <QCloseEvent>
#include <QCoreApplication>
#include <QDateTime>
#include <QDialogButtonBox>
#include <QListWidget>
#include <QTableWidget>
#include <QHeaderView>
#include <QDockWidget>
#include <QDragEnterEvent>
#include <QDropEvent>
#include <QFileDialog>
#include <QMimeData>
#include <QToolButton>
#include <QFileInfo>
#include <QGridLayout>
#include <QHBoxLayout>
#include <QInputDialog>
#include <QKeyEvent>
#include <QMenu>
#include <QMessageBox>
#include <QMouseEvent>
#include <QPainter>
#include <QPushButton>
#include <QRegularExpression>
#include <QDir>
#include <QUrl>
#include <QSettings>
#include <QShortcut>
#include <QStatusBar>
#include <QTimer>
#include <QToolBar>
#include <QVBoxLayout>
#include <QWheelEvent>

#include <algorithm>
#include <memory>
#include <mutex>
#include <cmath>
#include <functional>
#include <vector>

namespace {

const QStringList kGroupColors = {"#e53935", "#1e88e5", "#43a047", "#fb8c00", "#8e24aa",
                                  "#00897b", "#6d4c41", "#d81b60", "#3949ab", "#7cb342"};
const char *kAuto = "Tự động (đổi nét theo cỡ ô — cách cũ)";
// Cách của Xiaowei: MỖI MÁY 1 LUỒNG CỐ ĐỊNH, KHÔNG BAO GIỜ ĐỔI. Ô nhỏ và khung lớn vẽ cùng 1 luồng
// (to hay nhỏ) → chọn máy là nét ngay, không mở lại luồng, không khựng.
const char *kFixed = "Cố định 720p — giống Xiaowei (khuyên dùng)";

struct Preset { const char *name; Quality q; };
const Preset kPresets[] = {
    {kFixed, {720, 1500000, 20}},
    {"Thấp (480p)", {480, 1000000, 20}},
    {"Vừa (720p)", {720, 2500000, 25}},
    {"Cao (1080p)", {1080, 5000000, 30}},
    {"Gốc", {0, 8000000, 30}},
};

// Bậc nét Tự động: (cạnh dài hiển thị tối đa, thông số)
struct Tier { int limit; Quality q; };
const Tier kTiers[] = {
    {300, {320, 500000, 15}},
    {500, {480, 900000, 20}},
    {800, {720, 2000000, 25}},
    {1000000000, {1080, 5000000, 30}},
};
const Quality kIdle = {320, 250000, 3};      // máy khuất > 15 giây: gần như nghỉ

Quality autoTier(int longSide, int nDevices)
{
    if (longSide <= 0)
        return kIdle;
    Quality q = kTiers[3].q;
    for (const Tier &t : kTiers)
        if (longSide <= t.limit) {
            q = t.q;
            break;
        }
    if (q.maxSize <= 480) {                       // càng nhiều máy, ô nhỏ càng ít hình/giây (ô chỉ để nhìn tổng quan;
        if (nDevices > 60) {                      // máy đang điều khiển có luồng nét riêng 25-30 hình/giây)
            q.fps = std::min(q.fps, 4);
            q.bitrate = int(q.bitrate * 0.5);
        } else if (nDevices > 30) {
            q.fps = std::min(q.fps, 6);
            q.bitrate = int(q.bitrate * 0.6);
        } else if (nDevices > 15) {
            q.fps = std::min(q.fps, 10);
            q.bitrate = int(q.bitrate * 0.8);
        }
    }
    return q;
}

// máy qua WiFi: băng thông chung 1 router → giới hạn nét / bitrate để đỡ giật
static Quality wifiCap(Quality q)
{
    if (q.maxSize == 0 || q.maxSize > 720)
        q.maxSize = 720;
    q.bitrate = std::min(q.bitrate, 1500000);
    q.fps = std::min(q.fps, 20);
    return q;
}

// khung lớn: tối đa 720p nhưng 30 hình/giây → mượt, ít trễ (1080p làm điện thoại mã hoá chậm, trễ hơn)
static Quality focusQuality(int longSide)
{
    if (longSide <= 500)
        return autoTier(longSide, 1);
    return Quality{720, 3000000, 30};
}

static Quality forSerial(const QString &serial, const Quality &q)
{
    return Wifi::isWifiSerial(serial) ? wifiCap(q) : q;
}


qint64 nowMs() { return QDateTime::currentMSecsSinceEpoch(); }

QStringList localPaths(const QMimeData *m)
{
    QStringList out;
    for (const QUrl &u : m->urls())
        if (u.isLocalFile() && !u.toLocalFile().isEmpty())
            out << u.toLocalFile();
    return out;
}

const QList<QPair<QString, QString>> kPushDirs = {
    {"Download  (/sdcard/Download)", "/sdcard/Download/"},
    {"Ảnh / Video - hiện trong Thư viện  (/sdcard/DCIM/Camera)", "/sdcard/DCIM/Camera/"},
    {"Pictures  (/sdcard/Pictures)", "/sdcard/Pictures/"},
    {"Documents  (/sdcard/Documents)", "/sdcard/Documents/"},
    {"Music  (/sdcard/Music)", "/sdcard/Music/"},
};

// Bộ lọc sự kiện dùng lambda (khỏi phải tạo lớp con cho QLabel)
class LambdaFilter : public QObject
{
public:
    LambdaFilter(QObject *parent, std::function<bool(QEvent *)> f) : QObject(parent), m_f(std::move(f)) {}
    bool eventFilter(QObject *, QEvent *e) override { return m_f(e); }
private:
    std::function<bool(QEvent *)> m_f;
};

QPushButton *keyButton(const QString &text, const QString &tip, QWidget *parent)
{
    auto *b = new QPushButton(text, parent);
    b->setToolTip(tip);
    return b;
}

} // namespace

// =====================================================================================
// ScreenView
// =====================================================================================
ScreenView::ScreenView(Device *d, MainWindow *w, QSize minSize, QWidget *parent)
    : QWidget(parent), m_dev(d), m_wall(w)
{
    setMinimumSize(minSize);
    setAttribute(Qt::WA_OpaquePaintEvent);
    setFocusPolicy(Qt::ClickFocus);
    connect(d, &Device::frame, this, &ScreenView::onFrame);
}

double ScreenView::aspect() const
{
    int w = m_dev->vidW, h = m_dev->vidH;
    if (!w || !h) {
        w = m_dev->frameW;
        h = m_dev->frameH;
    }
    if (w && h)
        return double(h) / w;                      // theo màn hình THẬT → ô không co giãn liên tục
    if (!m_img.isNull())
        return double(m_img.height()) / m_img.width();
    return 2.0;
}

void ScreenView::applySize(bool force)
{
    if (!m_fixedW)
        return;
    const double r = aspect();
    if (!force && m_ratio > 0 && std::fabs(r - m_ratio) < 0.01)
        return;
    m_ratio = r;
    setFixedSize(m_fixedW, std::max(40, int(std::lround(m_fixedW * r))));
    emit resized();
}

void ScreenView::setFixedWidthMode(int w)
{
    m_fixedW = w;
    applySize(true);
}

void ScreenView::setAuxSource(Device *aux)
{
    m_aux = aux;
    m_auxLive = false;
    if (aux)
        connect(aux, &Device::frame, this, &ScreenView::onAuxFrame);
}

void ScreenView::onAuxFrame(const QImage &img)
{
    if (!m_aux)
        return;
    m_aux->frameBusy = false;
    if (!isVisible())
        return;
    m_auxLive = true;                                   // đã có hình nét → bỏ hình 320p của luồng chính
    m_img = img;
    update();
}

void ScreenView::onFrame(const QImage &img)
{
    m_dev->frameBusy = false;
    if (!isVisible() || (m_auxLive && m_aux))
        return;
    m_img = img;
    if (m_fixedW)
        applySize();
    update();
}

QRect ScreenView::target() const
{
    if (m_img.isNull())
        return {};
    QSize s = m_img.size().scaled(size(), Qt::KeepAspectRatio);
    return QRect((width() - s.width()) / 2, (height() - s.height()) / 2, s.width(), s.height());
}

void ScreenView::paintEvent(QPaintEvent *)
{
    QPainter p(this);
    p.fillRect(rect(), Qt::white);
    const QRect r = target();
    if (r.isValid()) {
        if (r.size() != m_img.size())
            p.setRenderHint(QPainter::SmoothPixmapTransform);
        p.drawImage(r, m_img);
    } else {
        p.setPen(QColor("#888"));
        p.drawText(rect(), Qt::AlignCenter, "...");
    }
}

bool ScreenView::norm(const QPointF &pos, double &nx, double &ny) const
{
    const QRect r = target();
    if (!r.isValid() || r.width() == 0)
        return false;
    nx = std::clamp((pos.x() - r.x()) / r.width(), 0.0, 1.0);
    ny = std::clamp((pos.y() - r.y()) / r.height(), 0.0, 1.0);
    return true;
}

void ScreenView::mousePressEvent(QMouseEvent *e)
{
    setFocus();
    m_wall->setActive(m_dev);
    // ô nhỏ tắt cảm ứng: bấm chỉ để chọn máy lên khung lớn, KHÔNG chạm xuống điện thoại (không làm lệch script)
    m_noTouch = m_fixedW > 0 && !m_wall->tileTouchOn();
    if (m_noTouch)
        return;
    double nx, ny;
    if (e->button() == Qt::LeftButton && norm(e->position(), nx, ny))
        m_wall->dispatchTouch(m_dev, ACTION_DOWN, nx, ny);
    else if (e->button() == Qt::RightButton)
        m_wall->dispatchKey(m_dev, KEY_BACK);
}

void ScreenView::mouseMoveEvent(QMouseEvent *e)
{
    if (m_noTouch)
        return;
    double nx, ny;
    if ((e->buttons() & Qt::LeftButton) && norm(e->position(), nx, ny))
        m_wall->dispatchTouch(m_dev, ACTION_MOVE, nx, ny);
}

void ScreenView::mouseReleaseEvent(QMouseEvent *e)
{
    if (m_noTouch) {
        m_noTouch = false;
        return;
    }
    double nx, ny;
    if (e->button() == Qt::LeftButton && norm(e->position(), nx, ny))
        m_wall->dispatchTouch(m_dev, ACTION_UP, nx, ny);
}

void ScreenView::keyPressEvent(QKeyEvent *e)
{
    if (!m_wall->handleKey(e, m_dev))
        QWidget::keyPressEvent(e);
}

// =====================================================================================
// Tile (ô máy nhỏ)
// =====================================================================================
static const int kHeaderH = 22, kPad = 3;

Tile::Tile(Device *d, MainWindow *w) : device(d), m_wall(w)
{
    setObjectName("tile");
    setActive(false);
    auto *header = new QWidget;
    header->setFixedHeight(kHeaderH);
    auto *head = new QHBoxLayout(header);
    head->setContentsMargins(0, 0, 0, 0);
    check = new QCheckBox;
    check->setChecked(true);
    num = new QLabel;
    num->setStyleSheet("font-size:11px; font-weight:bold; border:none");
    groupLbl = new QLabel;
    groupLbl->hide();
    m_netLbl = new QLabel;
    m_netLbl->hide();
    title = new QLabel(d->serial);
    title->setStyleSheet("font-size:11px; border:none");
    title->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Fixed);
    title->setContextMenuPolicy(Qt::CustomContextMenu);
    title->installEventFilter(new LambdaFilter(title, [this](QEvent *e) {
        if (e->type() == QEvent::MouseButtonDblClick) {
            m_wall->openBig(device);
            return true;
        }
        return false;
    }));
    connect(title, &QLabel::customContextMenuRequested, this, [this](const QPoint &pos) {
        QMenu m(this);
        m.addAction("✏️ Đặt tên máy...", this, [this] { m_wall->renameDevice(device); });
        m.addAction("🔍 Mở cửa sổ riêng", this, [this] { m_wall->openBig(device); });
        m.addSeparator();
        if (Wifi::isWifiSerial(device->serial))
            m.addAction("🔌 Về lại cắm cáp (máy này)", this, [this] { m_wall->wifiDisableOn({device}); });
        else
            m.addAction("📶 Chuyển máy này sang WiFi", this, [this] { m_wall->wifiEnableOn({device}); });
        m.addSeparator();
        m.addAction("🔦 Bật đèn pin (máy này)", this, [this] { m_wall->torchOn({device}, true); });
        m.addAction("⚫ Tắt đèn pin (máy này)", this, [this] { m_wall->torchOn({device}, false); });
        m.addSeparator();
        m_wall->addVideoFixActions(&m, device);
        m.exec(title->mapToGlobal(pos));
    });
    head->addWidget(check);
    head->addWidget(num);
    head->addWidget(groupLbl);
    head->addWidget(m_netLbl);
    head->addWidget(title, 1);
    setAcceptDrops(true);

    view = new ScreenView(d, w, QSize(40, 40));
    connect(view, &ScreenView::resized, this, &Tile::fit);
    auto *lay = new QVBoxLayout(this);
    lay->setContentsMargins(kPad, kPad, kPad, kPad);
    lay->setSpacing(2);
    lay->addWidget(header);
    lay->addWidget(view);
    statusText = d->serial;
    connect(d, &Device::status, this, [this](const QString &t) {
        statusText = t;
        refreshTitle();
    });
    refreshTitle();
}

void Tile::fit()
{
    const int b = 2;
    setFixedSize(view->minimumWidth() + 2 * (kPad + b), view->minimumHeight() + kHeaderH + 2 + 2 * (kPad + b));
}

void Tile::setNet(const QString &code, const QString &text)
{
    const QString key = code + "|" + text;
    if (key == m_netState)
        return;                                    // không đổi → không vẽ lại
    m_netState = key;
    if (code == "none") {
        m_netLbl->hide();
        return;
    }
    static const QHash<QString, QString> colors = {{"ok", "#2e7d32"}, {"wait", "#f9a825"}, {"busy", "#1e88e5"},
                                                   {"lost", "#e53935"}, {"error", "#e53935"}, {"relay_off", "#e53935"}};
    m_netLbl->setText(" 🌐 ");
    m_netLbl->setToolTip("Mạng USB: " + text);
    m_netLbl->setStyleSheet(QString("background:%1; color:white; border-radius:3px; font-size:10px; border:none")
                                .arg(colors.value(code, "#999")));
    m_netLbl->show();
}

void Tile::dragEnterEvent(QDragEnterEvent *e)
{
    if (e->mimeData()->hasUrls()) {
        e->acceptProposedAction();
        setStyleSheet("#tile{border:3px dashed #1a73e8; border-radius:4px}");
    }
}

void Tile::dragLeaveEvent(QDragLeaveEvent *)
{
    setActive(m_wall->active() == device);
}

void Tile::dropEvent(QDropEvent *e)
{
    setActive(m_wall->active() == device);
    const QStringList paths = localPaths(e->mimeData());
    if (!paths.isEmpty()) {
        e->acceptProposedAction();
        m_wall->handleDrop(device, paths);
    }
}

void Tile::setIndex(int i) { num->setText(QString("#%1").arg(i)); }

void Tile::setGroup(const QString &name, const QString &color)
{
    if (name.isEmpty()) {
        groupLbl->hide();
        return;
    }
    groupLbl->setText(" " + name + " ");
    groupLbl->setStyleSheet(QString("background:%1; color:white; border-radius:3px; font-size:10px;"
                                    "font-weight:bold; border:none").arg(color));
    groupLbl->show();
}

void Tile::setActive(bool on)
{
    setStyleSheet(QString("#tile{border:2px solid %1; border-radius:4px}").arg(on ? "#1a73e8" : "#c8c8c8"));
}

void Tile::flashWarn()
{
    setStyleSheet("#tile{border:3px solid #e53935; border-radius:4px}");
    QTimer::singleShot(1500, this, [this] { setActive(m_wall->active() == device); });
}

void Tile::refreshTitle()
{
    const QString nick = Names::get(device->serial);
    const QString model = device->model();
    QString text = statusText;
    if (!nick.isEmpty()) {
        const bool connected = statusText == QString("%1 (%2)").arg(model, device->serial);
        text = connected ? QString("%1 (%2)").arg(nick, device->serial) : nick + " · " + statusText;
    }
    if (Wifi::isWifiSerial(device->serial) && !text.startsWith("📶"))
        text = "📶 " + text;
    title->setText(text);
    QString tip = text;
    if (!model.isEmpty())
        tip += "\nModel: " + model;
    tip += "\nChuột phải vào tên = đặt tên · Double-click = mở cửa sổ riêng";
    title->setToolTip(tip);
}

// =====================================================================================
// FocusPanel (máy đang chọn hiện to)
// =====================================================================================
FocusPanel::FocusPanel(MainWindow *w) : m_wall(w)
{
    setObjectName("focus");
    setStyleSheet("#focus{border:2px solid #1a73e8; border-radius:4px; background:#fff}");
    setMinimumWidth(200);
    setAcceptDrops(true);
    auto *lay = new QVBoxLayout(this);
    lay->setContentsMargins(4, 4, 4, 4);
    lay->setSpacing(4);
    m_title = new QLabel("Click 1 máy để hiện to ở đây");
    m_title->setAlignment(Qt::AlignCenter);
    m_title->setStyleSheet("font-size:13px; font-weight:bold; color:#1a73e8; border:none");
    m_title->setSizePolicy(QSizePolicy::Ignored, QSizePolicy::Fixed);
    m_title->setContextMenuPolicy(Qt::CustomContextMenu);
    connect(m_title, &QLabel::customContextMenuRequested, this, [this](const QPoint &pos) {
        if (!m_dev)
            return;
        QMenu m(this);
        m.addAction("✏️ Đặt tên máy...", this, [this] { m_wall->renameDevice(m_dev); });
        m.addSeparator();
        m.addAction("🔦 Bật đèn pin (máy này)", this, [this] { m_wall->torchOn({m_dev}, true); });
        m.addAction("⚫ Tắt đèn pin (máy này)", this, [this] { m_wall->torchOn({m_dev}, false); });
        m.addSeparator();
        m_wall->addVideoFixActions(&m, m_dev);
        m.exec(m_title->mapToGlobal(pos));
    });
    lay->addWidget(m_title);
    m_holder = new QVBoxLayout;
    m_hint = new QLabel("Chưa chọn máy");
    m_hint->setAlignment(Qt::AlignCenter);
    m_hint->setStyleSheet("color:#999; border:none");
    m_holder->addWidget(m_hint, 1);
    lay->addLayout(m_holder, 1);
    auto *bar = new QHBoxLayout;
    const struct { const char *t; int k; const char *tip; } keys[] = {
        {"◀", KEY_BACK, "Back"}, {"●", KEY_HOME, "Home"}, {"■", KEY_RECENTS, "Recents"},
        {"🔉", KEY_VOL_DOWN, "Vol-"}, {"🔊", KEY_VOL_UP, "Vol+"}, {"⏻", KEY_POWER, "Power"}};
    for (const auto &k : keys) {
        auto *b = keyButton(QString::fromUtf8(k.t), k.tip, this);
        const int code = k.k;
        connect(b, &QPushButton::clicked, this, [this, code] {
            if (m_dev)
                m_wall->dispatchKey(m_dev, code);
        });
        bar->addWidget(b);
    }
    lay->addLayout(bar);
}

void FocusPanel::dragEnterEvent(QDragEnterEvent *e)
{
    if (e->mimeData()->hasUrls() && m_dev)
        e->acceptProposedAction();
}

void FocusPanel::dropEvent(QDropEvent *e)
{
    const QStringList paths = localPaths(e->mimeData());
    if (!paths.isEmpty() && m_dev) {
        e->acceptProposedAction();
        m_wall->handleDrop(m_dev, paths);
    }
}

void FocusPanel::setDevice(Device *d, const QImage &first)
{
    if (d == m_dev)
        return;
    if (m_view) {
        m_holder->removeWidget(m_view);
        m_view->deleteLater();
        m_view = nullptr;
    }
    m_dev = d;
    if (!d) {
        m_hint->show();
        m_title->setText("Click 1 máy để hiện to ở đây");
        return;
    }
    m_hint->hide();
    m_view = new ScreenView(d, m_wall, QSize(160, 280));
    if (!first.isNull())
        m_view->setImage(first);                   // hiện ngay khung hình hiện tại
    m_holder->addWidget(m_view, 1);
    refreshTitle();
}

void FocusPanel::refreshTitle()
{
    if (!m_dev)
        return;
    QString name = Names::get(m_dev->serial);
    if (name.isEmpty())
        name = m_dev->model();
    m_title->setText(name.isEmpty() ? "⭐ " + m_dev->serial : QString("⭐ %1 (%2)").arg(name, m_dev->serial));
}

// =====================================================================================
// BigWindow (cửa sổ riêng)
// =====================================================================================
BigWindow::BigWindow(Device *d, MainWindow *w) : device(d), m_wall(w)
{
    setAttribute(Qt::WA_DeleteOnClose);
    setAcceptDrops(true);
    resize(450, 900);
    auto *lay = new QVBoxLayout(this);
    view = new ScreenView(d, w, QSize(300, 600));
    lay->addWidget(view, 1);
    auto *bar = new QHBoxLayout;
    const struct { const char *t; int k; } keys[] = {{"◀", KEY_BACK}, {"●", KEY_HOME}, {"■", KEY_RECENTS}, {"⏻", KEY_POWER}};
    for (const auto &k : keys) {
        auto *b = new QPushButton(QString::fromUtf8(k.t));
        const int code = k.k;
        connect(b, &QPushButton::clicked, this, [w, d, code] { w->dispatchKey(d, code); });
        bar->addWidget(b);
    }
    lay->addLayout(bar);
    refreshTitle();
}

void BigWindow::dragEnterEvent(QDragEnterEvent *e)
{
    if (e->mimeData()->hasUrls())
        e->acceptProposedAction();
}

void BigWindow::dropEvent(QDropEvent *e)
{
    const QStringList paths = localPaths(e->mimeData());
    if (!paths.isEmpty()) {
        e->acceptProposedAction();
        m_wall->handleDrop(device, paths);
    }
}

void BigWindow::refreshTitle()
{
    const QString nick = Names::get(device->serial);
    setWindowTitle(nick.isEmpty() ? (device->model().isEmpty() ? device->serial : device->model())
                                  : QString("%1 (%2)").arg(nick, device->serial));
}

// =====================================================================================
// MainWindow
// =====================================================================================
MainWindow::MainWindow()
{
    setWindowTitle("PhoneWall (C++)");
    resize(1400, 850);
    setAcceptDrops(true);
    m_netAuto = QSettings("PhoneWall", "PhoneWall").value("net_auto_reconnect", "true").toString() == "true";
    buildUi();
    m_net = new UsbNet([this](const QString &m) { logAsync(m); });
    {
        QPointer<MainWindow> self(this);
        Adb::setLogger([self](const QString &m) {
            QMetaObject::invokeMethod(qApp, [self, m] { if (self) self->log(m); }, Qt::QueuedConnection);
        });
        std::thread([self] {                            // ghi rõ adb.exe + phiên bản đang dùng
            const QString v = Adb::versionInfo();
            QMetaObject::invokeMethod(qApp, [self, v] { if (self) self->log("adb: " + v); }, Qt::QueuedConnection);
        }).detach();
    }
    m_groups = Groups::load();
    reloadGroupCombo();

    auto *sizeTimer = new QTimer(this);
    connect(sizeTimer, &QTimer::timeout, this, &MainWindow::updateDisplaySizes);
    sizeTimer->start(400);
    auto *statsTimer = new QTimer(this);
    connect(statsTimer, &QTimer::timeout, this, &MainWindow::updateStats);
    statsTimer->start(2000);
    m_statsT = nowMs();
    auto *namesTimer = new QTimer(this);
    connect(namesTimer, &QTimer::timeout, this, [this] {
        if (Names::changedSinceLastCheck())
            refreshNames();                         // toolclick / Coord / bản Python vừa đổi tên
    });
    namesTimer->start(2000);
    Names::changedSinceLastCheck();
    auto *dispTimer = new QTimer(this);                // Coord "📐 Kiểm tra độ phân giải" đọc file này
    connect(dispTimer, &QTimer::timeout, this, &MainWindow::writeDisplayInfo);
    dispTimer->start(2000);

    // tự nhận máy mới cắm (không cần bấm Quét máy)
    m_hotplugThread = std::thread([this] {
      try {
        for (int i = 0; i < 50 && !m_quit; ++i)
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
        while (!m_quit) {
            const QString server = QCoreApplication::applicationDirPath() + "/scrcpy-server";
            if (QFileInfo::exists(server)) {
                QStringList hidden;
                const QStringList devs = Wifi::dedup(Adb::listDevicesCached(2500), &hidden);
                QMetaObject::invokeMethod(this, [this, devs, hidden] {
                    bool need = false;
                    for (const QString &s : devs)
                        need = need || !m_devices.contains(s);
                    for (const QString &s : hidden)
                        need = need || m_devices.contains(s);   // ô USB còn đó dù máy đã chạy WiFi
                    if (need)
                        refresh();
                }, Qt::QueuedConnection);
            }
            for (int i = 0; i < 30 && !m_quit; ++i)
                std::this_thread::sleep_for(std::chrono::milliseconds(100));
        }
      } catch (...) {
      }
    });
    QTimer::singleShot(200, this, &MainWindow::refresh);

    auto *netTimer = new QTimer(this);                // huy hiệu 🌐 trên từng ô máy
    connect(netTimer, &QTimer::timeout, this, &MainWindow::updateNetBadges);
    netTimer->start(2000);
    m_netThread = std::thread([this] {
        try {
            netStartup();
        } catch (...) {
        }
    });
    m_wifiThread = std::thread([this] {
        try {
            wifiLoop();
        } catch (...) {
        }
    });
}

MainWindow::~MainWindow()
{
    m_quit = true;
    if (m_focusAux) {
        Device *a = m_focusAux;
        m_focusAux = nullptr;
        disconnect(a, nullptr, nullptr, nullptr);
        a->stop();
        delete a;
    }
    if (m_hotplugThread.joinable())
        m_hotplugThread.join();
    if (m_netThread.joinable())
        m_netThread.join();
    if (m_wifiThread.joinable())
        m_wifiThread.join();
}

void MainWindow::buildUi()
{
    QSettings st("PhoneWall", "PhoneWall");

    // ---- hàng 1 ----
    QToolBar *tb = addToolBar("main");
    tb->setMovable(false);
    tb->addAction("🔄 Quét máy", this, &MainWindow::refresh);
    tb->addAction("✏️ Đặt tên", this, [this] { renameDevice(m_active); });
    m_sync = new QCheckBox("Đồng bộ");
    m_sync->setToolTip("Thao tác trên 1 máy được phát cho mọi máy được tick");
    tb->addWidget(m_sync);
    m_smart = new QCheckBox("🎯 Click theo nút");
    m_smart->setToolTip("Khi Đồng bộ: bấm 1 nút trên máy chính → tìm đúng nút đó trên từng máy rồi bấm vào giữa nút\n"
                        "(khác bản app / khác Android / khác vị trí cuộn vẫn trúng). Chậm hơn ~1 giây mỗi cú bấm.\n"
                        "Vuốt, giữ lâu, bàn phím, chỗ không phải nút → vẫn theo toạ độ như cũ.");
    m_smart->setChecked(st.value("smartClick", false).toBool());
    connect(m_smart, &QCheckBox::toggled, this, [this](bool on) {
        QSettings("PhoneWall", "PhoneWall").setValue("smartClick", on);
        log(on ? "🎯 Click theo nút: BẬT (chỉ có tác dụng khi Đồng bộ nhiều máy)" : "🎯 Click theo nút: TẮT");
    });
    tb->addWidget(m_smart);
    tb->addAction("Chọn hết", this, [this] { checkAll(true); });
    tb->addAction("Bỏ chọn", this, [this] { checkAll(false); });
    tb->addSeparator();
    const struct { const char *t; int k; } keys[] = {{"Back", KEY_BACK}, {"Home", KEY_HOME}, {"Recents", KEY_RECENTS},
                                                     {"Vol+", KEY_VOL_UP}, {"Vol-", KEY_VOL_DOWN}, {"Power", KEY_POWER}};
    for (const auto &k : keys) {
        const int code = k.k;
        tb->addAction(k.t, this, [this, code] { dispatchKey(m_active, code); });
    }
    tb->addSeparator();
    tb->addAction("📋 Copy", this, [this] { copyFromPhone(COPY_KEY_COPY); });
    tb->addAction("📥 Dán", this, &MainWindow::pasteToPhone);
    tb->addSeparator();

    auto *apkBtn = new QToolButton;
    apkBtn->setText("📦 Cài APK / File");
    apkBtn->setPopupMode(QToolButton::InstantPopup);
    apkBtn->setToolTip("Cài APK, gửi file vào máy (hoặc kéo thả file vào ô máy)");
    auto *amenu = new QMenu(apkBtn);
    amenu->addAction("✅ Cài APK cho TẤT CẢ máy đang tick...", this, [this] {
        const QList<Device *> devs = tickedDevices();
        if (devs.isEmpty())
            return;
        const QStringList files = QFileDialog::getOpenFileNames(this, QString("Chọn file APK cài cho %1 máy đang tick").arg(devs.size()),
                                                                "", "Ứng dụng Android (*.apk *.xapk *.apks *.apkm);;Tất cả (*.*)");
        if (!files.isEmpty())
            installApksOn(devs, files);
    });
    amenu->addAction("✅ Gửi file cho TẤT CẢ máy đang tick...", this, [this] {
        const QList<Device *> devs = tickedDevices();
        if (devs.isEmpty())
            return;
        const QStringList files = QFileDialog::getOpenFileNames(this, QString("Chọn file gửi cho %1 máy đang tick").arg(devs.size()));
        if (files.isEmpty())
            return;
        const QString remote = askRemoteDir(files);
        if (!remote.isEmpty())
            pushPathsOn(devs, files, remote);
    });
    amenu->addSeparator();
    amenu->addAction("📦 Cài APK... (.apk .xapk .apks)", this, [this] {
        const QStringList files = QFileDialog::getOpenFileNames(this, "Chọn file APK", "",
                                                                "Ứng dụng Android (*.apk *.xapk *.apks *.apkm);;Tất cả (*.*)");
        if (!files.isEmpty())
            installApks(m_active, files);
    });
    amenu->addAction("📄 Gửi file vào máy...", this, [this] {
        const QStringList files = QFileDialog::getOpenFileNames(this, "Chọn file gửi vào máy");
        if (!files.isEmpty())
            pushPaths(m_active, files);
    });
    amenu->addAction("📁 Gửi cả thư mục vào máy...", this, [this] {
        const QString d = QFileDialog::getExistingDirectory(this, "Chọn thư mục gửi vào máy");
        if (!d.isEmpty())
            pushPaths(m_active, {d});
    });
    amenu->addSeparator();
    amenu->addAction("📤 Xuất app từ máy đang chọn (ra file / cài sang máy khác)...", this, &MainWindow::exportAppDialog);
    amenu->addAction("🗑 Gỡ app...", this, &MainWindow::uninstallDialog);
    amenu->addSeparator();
    amenu->addAction("🧦 Điền proxy vào SocksDroid (app đã mở sẵn)...", this, &MainWindow::proxyDialog);
    apkBtn->setMenu(amenu);
    tb->addWidget(apkBtn);
    tb->addAction("🧹 Đóng hết app", this, &MainWindow::closeAllDialog)
        ->setToolTip("Đóng tất cả app đang chạy trên các máy đang tick (trừ app mạng / bàn phím / màn hình chính)");
    tb->addAction("📲 Mở app", this, &MainWindow::launchAppDialog)
        ->setToolTip("Mở cùng 1 app trên mọi máy đang đồng bộ (không phụ thuộc icon nằm đâu) → các máy cùng 1 màn hình");
    tb->addAction("🌐 Mạng USB", this, &MainWindow::openNetWindow)
        ->setToolTip("Cấp mạng cho điện thoại qua cáp USB, mỗi máy 1 proxy (thay NetLink)");
    auto *wifiBtn = new QToolButton;
    wifiBtn->setText("📶 WiFi");
    wifiBtn->setToolTip("Xem / điều khiển máy qua WiFi, không cần cáp");
    wifiBtn->setPopupMode(QToolButton::InstantPopup);
    auto *wmenu = new QMenu(wifiBtn);
    wmenu->addAction("📶 Chuyển sang WiFi — TẤT CẢ máy đang tick", this, &MainWindow::wifiEnable);
    wmenu->addAction("📶 Chuyển sang WiFi — chỉ máy đang chọn (máy hiện to)", this, [this] {
        if (!m_active)
            log("Hãy click chọn 1 máy trước");
        else
            wifiEnableOn({m_active});
    });
    wmenu->addAction("➕ Thêm máy WiFi theo IP...", this, &MainWindow::wifiAddByIp);
    wmenu->addSeparator();
    wmenu->addAction("🔌 Về lại cắm cáp — TẤT CẢ máy đang tick", this, &MainWindow::wifiDisable);
    wmenu->addAction("🔌 Về lại cắm cáp — chỉ máy đang chọn", this, [this] {
        if (m_active)
            wifiDisableOn({m_active});
    });
    wmenu->addSeparator();
    wmenu->addAction("📡 Bật WiFi điện thoại — TẤT CẢ máy đang tick", this, [this] { phoneWifi(tickedDevices(), true); });
    wmenu->addAction("📡 Bật WiFi điện thoại — chỉ máy đang chọn (máy hiện to)", this, [this] {
        if (m_active)
            phoneWifi({m_active}, true);
        else
            log("Hãy click chọn 1 máy trước");
    });
    wmenu->addAction("📡 Tắt WiFi điện thoại — TẤT CẢ máy đang tick", this, [this] { phoneWifi(tickedDevices(), false); });
    wmenu->addSeparator();
    wmenu->addAction("ℹ Hướng dẫn", this, [this] {
        QMessageBox::information(this, "Xem máy qua WiFi",
            "1. Cắm USB như bình thường, tick các máy cần chạy WiFi.\n"
            "2. Bấm 📶 WiFi → Chuyển sang WiFi. Xong thì rút cáp được.\n\n"
            "• PC và điện thoại phải chung 1 router. PC nên cắm dây LAN vào router.\n"
            "• Máy khởi động lại → chế độ WiFi tắt: cắm USB lại, PhoneWall tự bật lại WiFi.\n"
            "• Rớt WiFi → PhoneWall tự nối lại.\n"
            "• Nên đặt IP cố định cho từng máy trên router (DHCP reservation).\n"
            "• Máy WiFi tự giới hạn tối đa 720p / 20 hình/giây cho đỡ giật. 10–15 máy WiFi là hợp lý.\n"
            "• Ô có 📶 là máy đang chạy WiFi. Tên máy và nhóm giữ nguyên như khi cắm USB.");
    });
    wifiBtn->setMenu(wmenu);
    tb->addWidget(wifiBtn);
    auto *pwrBtn = new QToolButton;
    pwrBtn->setText("🌙 Tiết kiệm pin");
    pwrBtn->setToolTip("Tắt màn hình điện thoại mà vẫn xem / điều khiển trên PC");
    pwrBtn->setPopupMode(QToolButton::InstantPopup);
    auto *pmenu = new QMenu(pwrBtn);
    pmenu->addAction("🌙 Tắt màn hình máy đang tick (vẫn xem được trên PC)", this, [this] { setScreensOff(tickedDevices(), true); });
    pmenu->addAction("☀ Bật lại màn hình máy đang tick", this, [this] { setScreensOff(tickedDevices(), false); });
    pmenu->addSeparator();
    m_autoScreenOff = pmenu->addAction("Tự tắt màn hình mọi máy (cả máy mới cắm)");
    m_autoScreenOff->setCheckable(true);
    m_autoScreenOff->setChecked(st.value("autoScreenOff", false).toBool());
    connect(m_autoScreenOff, &QAction::toggled, this, [this](bool on) {
        QSettings("PhoneWall", "PhoneWall").setValue("autoScreenOff", on);
        QList<Device *> all;
        for (Device *d : m_devices)
            all << d;
        setScreensOff(all, on);
    });
    pmenu->addSeparator();
    pmenu->addAction("🔅 Giảm độ sáng thấp nhất + khoá màn hình dọc (máy đang tick)", this, [this] {
        runBatch("🔅 Giảm độ sáng", tickedDevices(), [](Device *d) {
            Adb::shell(d->serial, "settings put system screen_brightness_mode 0; settings put system screen_brightness 1; "
                                  "settings put system accelerometer_rotation 0; settings put system user_rotation 0", 10000);
            return Outcome{true, "độ sáng thấp nhất, khoá dọc"};
        }, 8);
    });
    pmenu->addAction("📱 Khoá màn hình DỌC (máy đang tick)", this, [this] {
        runBatch("📱 Khoá dọc", tickedDevices(), [](Device *d) { return Tools::lockPortrait(d->serial); }, 10);
    });
    pmenu->addAction("🔄 Bỏ ép dọc (cho game / app cần xoay ngang) (máy đang tick)", this, [this] {
        runBatch("🔄 Bỏ ép dọc", tickedDevices(), [](Device *d) { return Tools::unlockRotation(d->serial); }, 10);
    });
    pwrBtn->setMenu(pmenu);
    tb->addWidget(pwrBtn);
    auto *torchBtn = new QToolButton;
    torchBtn->setText("🔦 Đèn pin");
    torchBtn->setToolTip("Bật / tắt đèn pin điện thoại");
    torchBtn->setPopupMode(QToolButton::InstantPopup);
    auto *tmenu = new QMenu(torchBtn);
    tmenu->addAction("🔦 Bật đèn pin — máy đang chọn (máy hiện to)", this, [this] {
        if (m_active)
            torchOn({m_active}, true);
        else
            log("Hãy click chọn 1 máy trước");
    });
    tmenu->addAction("⚫ Tắt đèn pin — máy đang chọn (máy hiện to)", this, [this] {
        if (m_active)
            torchOn({m_active}, false);
        else
            log("Hãy click chọn 1 máy trước");
    });
    tmenu->addSeparator();
    tmenu->addAction("🔦 Bật đèn pin — TẤT CẢ máy đang tick", this, [this] { torchOn(tickedDevices(), true); });
    tmenu->addAction("⚫ Tắt đèn pin — TẤT CẢ máy đang tick", this, [this] { torchOn(tickedDevices(), false); });
    torchBtn->setMenu(tmenu);
    tb->addWidget(torchBtn);
    auto *diagBtn = new QToolButton;
    diagBtn->setText("🩺 Kiểm tra");
    diagBtn->setPopupMode(QToolButton::InstantPopup);
    auto *dmenu = new QMenu(diagBtn);
    dmenu->addAction("🩺 Kiểm tra các máy đang tick", this, &MainWindow::checkDevices);
    dmenu->addAction("☀ Bật màn hình + mở khóa vuốt (máy đang tick)", this, &MainWindow::wakeDevices);
    dmenu->addAction("🔄 Kết nối lại máy lỗi (máy đang tick)", this, &MainWindow::reconnectBad);
    dmenu->addAction("📐 Đồng bộ độ phân giải (click không lệch)...", this, &MainWindow::syncDisplayDialog);
    dmenu->addAction("🔎 So sánh màn hình các máy (tìm vì sao click lệch)...", this, &MainWindow::compareScreens);
    dmenu->addAction("📊 Độ trễ các máy (máy nào click chậm hơn)...", this, &MainWindow::latencyDialog);
    dmenu->addAction("🎮 Tắt lớp phủ HW (sửa hình chớp đen khi chơi game) — máy đang tick", this, [this] { hwOverlays(tickedDevices(), true); });
    dmenu->addAction("🎮 Bật lại lớp phủ HW — máy đang tick", this, [this] { hwOverlays(tickedDevices(), false); });
    dmenu->addAction("📧 Xuất tài khoản Gmail các máy đang tick...", this, &MainWindow::exportAccounts);
    dmenu->addSeparator();
    dmenu->addAction("🔁 Khởi động lại máy đang tick...", this, [this] { rebootDevices(tickedDevices()); });
    diagBtn->setMenu(dmenu);
    tb->addWidget(diagBtn);

    // ---- hàng 2: nhóm + hiển thị ----
    addToolBarBreak();
    QToolBar *gb = addToolBar("groups");
    gb->setMovable(false);
    gb->addWidget(new QLabel(" Nhóm: "));
    m_groupCombo = new QComboBox;
    m_groupCombo->setMinimumWidth(140);
    connect(m_groupCombo, &QComboBox::currentIndexChanged, this, [this] { groupSelected(); });
    gb->addWidget(m_groupCombo);
    gb->addAction("➕ Tạo nhóm", this, &MainWindow::createGroup)->setToolTip("Tạo nhóm từ các máy đang tick");
    gb->addAction("✏️ Cập nhật", this, &MainWindow::updateGroup)->setToolTip("Nhóm đang chọn = các máy đang tick");
    gb->addAction("🗑 Xoá nhóm", this, &MainWindow::deleteGroup);
    gb->addSeparator();
    m_onlyGroup = new QCheckBox("Chỉ hiện nhóm");
    connect(m_onlyGroup, &QCheckBox::toggled, this, [this] { relayout(); });
    gb->addWidget(m_onlyGroup);
    gb->addSeparator();
    m_focusOn = new QCheckBox("🔍 Máy chọn hiện to");
    gb->addWidget(m_focusOn);
    m_tileTouch = new QCheckBox("👆 Chạm ô nhỏ");
    m_tileTouch->setChecked(st.value("tile_touch", "true").toString() == "true");
    m_tileTouch->setToolTip("Bật: bấm vào ô nhỏ = chạm luôn xuống điện thoại.\n"
                            "Tắt: bấm ô nhỏ CHỈ để chọn máy lên khung lớn, không chạm xuống máy (không làm lệch script đang chạy).\n"
                            "Khung lớn vẫn chạm/điều khiển bình thường.");
    connect(m_tileTouch, &QCheckBox::toggled, this, [this](bool on) {
        QSettings("PhoneWall", "PhoneWall").setValue("tile_touch", on ? "true" : "false");
        log(on ? "👆 Ô nhỏ: BẬT cảm ứng (bấm ô = chạm xuống máy)" : "👆 Ô nhỏ: TẮT cảm ứng (bấm ô chỉ để chọn máy)");
    });
    gb->addWidget(m_tileTouch);
    gb->addSeparator();
    gb->addWidget(new QLabel(" Nét: "));
    m_quality = new QComboBox;
    m_quality->addItem(kAuto);
    for (const Preset &p : kPresets)
        m_quality->addItem(p.name);
    const QString savedQ = st.value("quality_v2", kFixed).toString();   // khoá mới: máy cũ đang lưu "Tự động" → về Cố định
    if (m_quality->findText(savedQ) >= 0)
        m_quality->setCurrentText(savedQ);
    m_quality->setToolTip("Cố định 720p (giống Xiaowei): mỗi máy 1 luồng 720p không đổi → chọn máy hiện to là nét ngay.\n"
                          "Nên bật GPU khi chạy nhiều máy.\n"
                          "Tự động (cách cũ): ô nhỏ nét thấp, chọn máy thì mở lại luồng nét cao → khựng 1-2 giây.");
    connect(m_quality, &QComboBox::currentTextChanged, this, [this](const QString &name) {
        QSettings("PhoneWall", "PhoneWall").setValue("quality_v2", name);
        for (const Preset &p : kPresets)
            if (name == p.name) {
                for (Device *d : m_devices)
                    if (d->quality() != forSerial(d->serial, p.q))
                        d->restart(forSerial(d->serial, p.q));
                log("Đổi độ nét: " + name);
                return;
            }
        m_autoSince.clear();
        log("Độ nét: Tự động");
    });
    gb->addWidget(m_quality);
    auto *gpu = new QCheckBox("GPU");
    gpu->setToolTip("Giải mã hình bằng card đồ hoạ (luồng 720p trở lên) — nên bật khi chạy nhiều máy ở Cố định 720p.\n"
                    "Nếu PhoneWall bị tắt đột ngột thì bỏ tick (driver card lỗi).");
    gpu->setChecked(st.value("gpu_decode", "false").toString() == "true");
    Device::setGpuAllowed(gpu->isChecked());
    connect(gpu, &QCheckBox::toggled, this, [](bool on) {
        QSettings("PhoneWall", "PhoneWall").setValue("gpu_decode", on ? "true" : "false");
        Device::setGpuAllowed(on);
    });
    gb->addWidget(gpu);
    gb->addWidget(new QLabel(" Cỡ: "));
    m_size = new QSlider(Qt::Horizontal);
    m_size->setRange(80, 900);
    m_size->setValue(220);
    m_size->setFixedWidth(110);
    m_size->setToolTip("Kéo để đổi cỡ ô (hoặc Ctrl + lăn chuột)");
    connect(m_size, &QSlider::valueChanged, this, [this](int w) {
        for (Tile *t : m_tiles)
            t->view->setFixedWidthMode(w);
        relayout();
    });
    gb->addWidget(m_size);
    gb->addWidget(new QLabel(" Cột: "));
    m_cols = new QSpinBox;
    m_cols->setRange(0, 40);
    m_cols->setSpecialValueText("Tự động");
    connect(m_cols, &QSpinBox::valueChanged, this, [this] { relayout(); });
    gb->addWidget(m_cols);

    for (int i = 1; i <= 9; ++i)
        connect(new QShortcut(QKeySequence(QString("Ctrl+%1").arg(i)), this), &QShortcut::activated, this,
                [this, i] { if (i < m_groupCombo->count()) m_groupCombo->setCurrentIndex(i); });
    connect(new QShortcut(QKeySequence("Ctrl+0"), this), &QShortcut::activated, this,
            [this] { m_groupCombo->setCurrentIndex(0); });

    // ---- khu chính: khung to | lưới máy ----
    m_gridHost = new QWidget;
    m_gridHost->setStyleSheet("background:#fff");
    m_grid = new QGridLayout(m_gridHost);
    m_grid->setSpacing(6);
    m_grid->setAlignment(Qt::AlignTop | Qt::AlignLeft);
    m_scroll = new QScrollArea;
    m_scroll->setWidgetResizable(true);
    m_scroll->setWidget(m_gridHost);
    m_scroll->viewport()->installEventFilter(this);
    m_focus = new FocusPanel(this);
    m_splitter = new QSplitter(Qt::Horizontal);
    m_splitter->addWidget(m_focus);
    m_splitter->addWidget(m_scroll);
    m_splitter->setStretchFactor(0, 0);
    m_splitter->setStretchFactor(1, 1);
    m_splitter->setChildrenCollapsible(false);
    m_splitter->setHandleWidth(6);
    setCentralWidget(m_splitter);
    const bool focusOn = st.value("focus_on", "true").toString() == "true";
    m_focusOn->setChecked(focusOn);
    m_focus->setVisible(focusOn);
    connect(m_focusOn, &QCheckBox::toggled, this, [this](bool on) {
        m_focus->setVisible(on);
        QSettings("PhoneWall", "PhoneWall").setValue("focus_on", on ? "true" : "false");
        if (on && m_active)
            m_focus->setDevice(m_active, m_tiles.contains(m_active->serial) ? m_tiles[m_active->serial]->view->image() : QImage());
        else if (!on)
            m_focus->setDevice(nullptr, {});
        QTimer::singleShot(0, this, &MainWindow::relayout);
    });
    QList<int> sizes;
    for (const QVariant &v : st.value("splitter").toList())
        sizes << v.toInt();
    m_splitter->setSizes(sizes.size() == 2 && sizes[0] > 50 ? sizes : QList<int>{460, 940});

    // ---- nhật ký + đồng hồ đo ----
    m_log = new QPlainTextEdit;
    m_log->setReadOnly(true);
    m_log->setMaximumBlockCount(500);
    auto *dock = new QDockWidget("Nhật ký", this);
    dock->setWidget(m_log);
    dock->setFeatures(QDockWidget::DockWidgetClosable | QDockWidget::DockWidgetMovable);
    addDockWidget(Qt::BottomDockWidgetArea, dock);
    resizeDocks({dock}, {110}, Qt::Vertical);
    m_stats = new QLabel;
    m_stats->setToolTip("Nhận = số hình máy gửi về/giây · Hiện = số hình vẽ lên màn hình/giây\n"
                        "Bỏ cao + UI trễ cao = PC quá tải. Nhận thấp = máy / cáp USB chậm.");
    statusBar()->addPermanentWidget(m_stats);
    statusBar()->showMessage("Click vào 1 máy để chọn. Ctrl+V dán chữ từ PC, Ctrl+C copy từ máy.");
}

void MainWindow::log(const QString &msg)
{
    m_log->appendPlainText(QDateTime::currentDateTime().toString("HH:mm:ss ") + msg);
    statusBar()->showMessage(msg, 5000);
}

QString MainWindow::label(Device *d) const
{
    if (!d)
        return {};
    QString n = Names::get(d->serial);
    if (n.isEmpty())
        n = d->model();
    return n.isEmpty() ? d->serial : n;
}

QString MainWindow::gkey(const QString &serial) const
{
    if (!Wifi::isWifiSerial(serial))
        return serial;
    const QString usb = Wifi::usbOf(serial);
    return usb.isEmpty() ? serial : usb;
}

Quality MainWindow::startQuality(int nTotal) const
{
    for (const Preset &p : kPresets)
        if (m_quality->currentText() == p.name)
            return p.q;
    return autoTier(int(m_size->value() * 2.05), nTotal);
}

// ---------------------------------------------------------------- thiết bị
void MainWindow::refresh()
{
    const QString server = QCoreApplication::applicationDirPath() + "/scrcpy-server";
    if (!QFileInfo::exists(server)) {
        QMessageBox::warning(this, "Thiếu file", "Không thấy file scrcpy-server cạnh PhoneWall.exe:\n" + server);
        return;
    }
    if (m_scanning.exchange(true))
        return;                                         // đang quét rồi
    statusBar()->showMessage("Đang quét máy...");
    QPointer<MainWindow> self(this);
    std::thread([self] {                                // gọi adb ở luồng phụ → giao diện không bị đứng
        const QStringList serials = Adb::listDevices();
        QMetaObject::invokeMethod(qApp, [self, serials] {
            if (!self)
                return;
            self->m_scanning = false;
            self->applyScan(serials);
        }, Qt::QueuedConnection);
    }).detach();
}

void MainWindow::applyScan(const QStringList &rawSerials)
{
    // 1 máy vừa cắm USB vừa chạy WiFi → chỉ giữ ô WiFi
    QStringList hiddenUsb;
    const QStringList serials = Wifi::dedup(rawSerials, &hiddenUsb);
    if (m_batchRunning == 0) {                          // đang chạy việc hàng loạt → để lần quét sau mới bỏ ô
        QStringList gone = hiddenUsb;
        QStringList savedAddrs;
        for (const auto &e : Wifi::saved())
            savedAddrs << e.addr;
        for (auto it = m_devices.begin(); it != m_devices.end(); ++it)
            if (Wifi::isWifiSerial(it.key()) && !rawSerials.contains(it.key()) && !savedAddrs.contains(it.key()))
                gone << it.key();                       // máy WiFi đã tắt WiFi / bỏ khỏi danh sách
        for (const QString &s : gone)
            if (m_devices.contains(s)) {
                log(QString("%1: bỏ ô %2 (%3)").arg(label(m_devices[s]), s,
                                                     Wifi::isWifiSerial(s) ? "đã tắt WiFi" : "máy đang chạy qua WiFi"));
                removeDevice(s);
            }
    }
    QSet<QString> all(serials.begin(), serials.end());
    for (auto it = m_devices.begin(); it != m_devices.end(); ++it)
        all.insert(it.key());
    int kicked = 0;
    for (const QString &s : serials) {
        if (m_devices.contains(s)) {
            Device *d = m_devices[s];
            if (d->wanted() && !d->controlReady()) {    // máy đang kẹt "chờ cắm lại" → nối lại ngay
                d->kick();
                ++kicked;
            }
            continue;
        }
        if (m_removing.contains(s))
            continue;                                   // ô cũ đang đóng → lần quét sau
        auto *d = new Device(s, m_nextPort++, forSerial(s, startQuality(all.size())), this);
        if (m_autoScreenOff && m_autoScreenOff->isChecked())
            d->screenOff = true;                        // tắt màn ngay khi phiên mở xong
        applyAutoDisplay(s);                            // 📐 độ phân giải mặc định (nếu đã bật)
        connect(d, &Device::clipboard, this, [this, d](const QString &text) {
            QApplication::clipboard()->setText(text);
            log(QString("Copy từ %1: %2").arg(label(d), text.left(40)));
        });
        connect(d, &Device::inputDropped, this, [this, d](const QString &r) { onInputDropped(d, r); });
        connect(d, &Device::logLine, this, [this, d](const QString &t) {
            // adb server khởi động lại → đã báo 1 dòng chung, không in lại cho từng máy
            if (t.startsWith(QStringLiteral("adb không thấy máy")) && nowMs() - Adb::lastMassDropMs() < 60000)
                return;
            log(label(d) + ": " + t);
        });
        m_devices[s] = d;
        auto *t = new Tile(d, this);
        t->view->setFixedWidthMode(m_size->value());
        m_tiles[s] = t;
        const QString g = groupOf(s);
        t->setGroup(g, groupColor(g));
        const QString cg = currentGroup();
        if (!cg.isEmpty()) {
            bool in = false;
            for (const auto &grp : m_groups)
                if (grp.first == cg)
                    in = grp.second.contains(gkey(s));
            t->check->setChecked(in);
        }
        d->start();
    }
    relayout();
    log(QString("%1 máy · adb: %2").arg(m_devices.size()).arg(Adb::exe()));
    if (kicked)
        log(QString("Nối lại ngay %1 máy đang mất kết nối").arg(kicked));
    if (!m_active && !m_tiles.isEmpty()) {
        QStringList keys = m_tiles.keys();
        keys.sort();
        setActive(m_devices[keys.first()]);
    }
}

void MainWindow::checkAll(bool v)
{
    for (Tile *t : m_tiles)
        t->check->setChecked(v);
}

// Bảng độ trễ: so các máy với nhau, máy chậm hơn hẳn (so với trung vị) tô đỏ. Cập nhật mỗi giây.
void MainWindow::torchOn(const QList<Device *> &devs, bool on)
{
    if (devs.isEmpty()) {
        log("Chưa tick máy nào");
        return;
    }
    runBatch(on ? "🔦 Bật đèn pin" : "⚫ Tắt đèn pin", devs,
             [on](Device *d) { return Tools::torch(d->serial, on); }, 10);
}

void MainWindow::latencyDialog()
{
    auto *dlg = new QDialog(this);
    dlg->setAttribute(Qt::WA_DeleteOnClose);
    dlg->setWindowTitle("📊 Độ trễ các máy — máy nào click chậm hơn");
    dlg->resize(900, 600);
    auto *v = new QVBoxLayout(dlg);
    auto *note = new QLabel(
        "<b>Gửi lệnh</b>: từ lúc bấm trên PC tới lúc lệnh ra khỏi PC (cao = USB/adb của máy đó nghẽn).<br>"
        "<b>Hình chậm</b>: hình máy đó đang về trễ hơn bình thường bao nhiêu (cao = máy/USB quá tải → thấy click chậm).<br>"
        "<b>Phản hồi chạm</b>: nhả chạm → khung hình mới đầu tiên (chỉ chính xác khi màn hình đứng yên, game chạy liên tục thì số nhỏ).<br>"
        "Bấm thử vài lần ở chế độ <b>Đồng bộ</b> rồi xem: ô <span style='color:#d32f2f'><b>đỏ</b></span> = chậm hơn hẳn các máy khác.");
    note->setWordWrap(true);
    v->addWidget(note);
    auto *table = new QTableWidget(0, 7);
    table->setHorizontalHeaderLabels({"Máy", "Serial", "Gửi lệnh (ms)", "Hình chậm (ms)", "Phản hồi chạm (ms)", "Hình/giây", "Nhận xét"});
    table->horizontalHeader()->setStretchLastSection(true);
    table->verticalHeader()->setVisible(false);
    table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    table->setSortingEnabled(false);
    v->addWidget(table, 1);
    auto *h = new QHBoxLayout;
    auto *reset = new QPushButton("Đặt lại số đo");
    h->addWidget(reset);
    h->addStretch(1);
    auto *close = new QPushButton("Đóng");
    h->addWidget(close);
    v->addLayout(h);
    connect(close, &QPushButton::clicked, dlg, &QDialog::close);
    QPointer<MainWindow> self(this);
    connect(reset, &QPushButton::clicked, dlg, [self] {
        if (self)
            for (Device *d : self->m_devices)
                d->resetLatency();
    });
    auto prev = std::make_shared<QHash<QString, long long>>();
    auto prevT = std::make_shared<qint64>(nowMs());
    auto refresh = [self, table, prev, prevT] {
        if (!self)
            return;
        const qint64 now = nowMs();
        const double dt = std::max<qint64>(1, now - *prevT) / 1000.0;
        *prevT = now;
        QStringList keys = self->serials();
        struct Row { QString name, serial; int send, video, resp; double fps; };
        QList<Row> rows;
        for (const QString &k : keys) {
            Device *d = self->m_devices.value(k);
            if (!d)
                continue;
            const long long n = d->nDecoded;
            const double fps = prev->contains(k) ? std::max(0.0, (n - prev->value(k)) / dt) : -1;
            (*prev)[k] = n;
            rows << Row{self->label(d), k, d->sendLagMs, d->videoLagMs, d->respMs, fps};
        }
        auto median = [&](auto get) {
            QList<int> v;
            for (const Row &r : rows)
                if (get(r) >= 0)
                    v << get(r);
            if (v.isEmpty())
                return -1;
            std::sort(v.begin(), v.end());
            return v[v.size() / 2];
        };
        const int mSend = median([](const Row &r) { return r.send; });
        const int mVideo = median([](const Row &r) { return r.video; });
        const int mResp = median([](const Row &r) { return r.resp; });
        auto slow = [](int val, int med, int extra) { return val >= 0 && med >= 0 && val > med * 2 && val > med + extra; };
        table->setRowCount(rows.size());
        for (int i = 0; i < rows.size(); ++i) {
            const Row &r = rows[i];
            const bool sS = slow(r.send, mSend, 50), sV = slow(r.video, mVideo, 150), sR = slow(r.resp, mResp, 200);
            QStringList why;
            if (sS)
                why << "gửi lệnh chậm (USB/adb nghẽn)";
            if (sV)
                why << "hình về chậm (máy/USB quá tải)";
            if (sR)
                why << "phản hồi chạm chậm";
            if (r.send < 0 && r.resp < 0)
                why << "chưa bấm lần nào";
            auto cell = [&](int col, const QString &t, bool red) {
                auto *it = table->item(i, col);
                if (!it) {
                    it = new QTableWidgetItem;
                    table->setItem(i, col, it);
                }
                it->setText(t);
                it->setForeground(QColor(red ? "#d32f2f" : "#000"));
                QFont f = it->font();
                f.setBold(red);
                it->setFont(f);
            };
            auto num = [](int x) { return x < 0 ? QString("—") : QString::number(x); };
            cell(0, r.name, sS || sV || sR);
            cell(1, r.serial, false);
            cell(2, num(r.send), sS);
            cell(3, num(r.video), sV);
            cell(4, num(r.resp), sR);
            cell(5, r.fps < 0 ? QString("—") : QString::number(r.fps, 'f', 1), false);
            cell(6, why.isEmpty() ? QString("bình thường") : why.join(" · "), sS || sV || sR);
        }
        table->resizeColumnsToContents();
    };
    auto *timer = new QTimer(dlg);
    connect(timer, &QTimer::timeout, dlg, refresh);
    timer->start(1000);
    refresh();
    dlg->show();
}

// Menu chuột phải: sửa hình trên PhoneWall sai khác điện thoại (kẹt khung cũ / nhấp nháy / chỉ thấy hình nền)
void MainWindow::addVideoFixActions(QMenu *m, Device *d)
{
    QPointer<Device> dp(d);
    m->addAction("🔄 Mở lại luồng hình (hình kẹt / nhấp nháy / khác điện thoại)", this, [this, dp] {
        if (!dp)
            return;
        dp->restart(dp->quality());
        log(label(dp) + ": mở lại luồng hình");
    });
    QAction *a = m->addAction("🧪 Bộ mã hoá phần mềm cho máy này (sửa hình nhấp nháy / chỉ thấy hình nền khi chạy game)");
    a->setCheckable(true);
    a->setChecked(Device::swEncoderOn(d->serial));
    connect(a, &QAction::toggled, this, [this, dp](bool on) {
        if (!dp)
            return;
        Device::setSwEncoder(dp->serial, on);
        dp->restart(dp->quality());
        log(label(dp) + (on ? ": dùng bộ mã hoá PHẦN MỀM (máy tốn CPU hơn một chút) — mở lại luồng hình"
                            : ": về bộ mã hoá phần cứng — mở lại luồng hình"));
    });
    QAction *b = m->addAction("🎮 Tắt lớp phủ HW cho máy này (sửa hình CHỚP ĐEN khi chơi game)");
    b->setCheckable(true);
    b->setChecked(Device::hwOverlaysOffOn(d->serial));
    connect(b, &QAction::toggled, this, [this, dp](bool on) {
        if (dp)
            hwOverlays({dp.data()}, on);
    });
}

void MainWindow::hwOverlays(const QList<Device *> &devs, bool off)
{
    if (devs.isEmpty()) {
        log("Chưa tick máy nào");
        return;
    }
    for (Device *d : devs)
        Device::setHwOverlaysOff(d->serial, off);
    runBatch(off ? "🎮 Tắt lớp phủ HW" : "🎮 Bật lại lớp phủ HW", devs, [off](Device *d) {
        const QString st = Device::applyHwOverlays(d->serial, off);
        return Outcome{true, (off ? "đã tắt lớp phủ HW (tự áp lại mỗi lần kết nối)" : "đã bật lại lớp phủ HW")
                                 + (st.isEmpty() ? QString() : " · " + st)};
    }, 10);
}

bool MainWindow::tileTouchOn() const
{
    return !m_tileTouch || m_tileTouch->isChecked();
}

void MainWindow::setActive(Device *d)
{
    const bool changed = d != m_active;
    m_active = d;
    for (Tile *t : m_tiles)
        t->setActive(t->device == d);
    if (m_focusOn->isChecked() && d) {
        m_focus->setDevice(d, m_tiles.contains(d->serial) ? m_tiles[d->serial]->view->image() : QImage());
        if (changed || !m_focusAux || m_focusAux->serial != d->serial)
            setFocusAux(d);                             // luồng nét riêng cho khung lớn: máy chính KHÔNG phải mở lại
        // cập nhật cỡ vẽ ngay (không chờ 0.4 giây) → khung lớn vẽ lại khung gốc cho nét
        QTimer::singleShot(0, this, &MainWindow::updateDisplaySizes);
        QTimer::singleShot(150, this, &MainWindow::updateDisplaySizes);
    }
}

void MainWindow::openBig(Device *d)
{
    if (!d)
        return;
    auto *w = new BigWindow(d, this);
    w->show();
    m_bigs.append(w);
}

void MainWindow::renameDevice(Device *d)
{
    if (!d) {
        log("Hãy click chọn 1 máy trước");
        return;
    }
    bool ok = false;
    const QString name = QInputDialog::getText(this, "Đặt tên máy", QString("Tên cho %1 (để trống = xoá tên):").arg(d->serial),
                                               QLineEdit::Normal, Names::get(d->serial), &ok).trimmed();
    if (!ok)
        return;
    const QString dup = name.isEmpty() ? QString() : Names::findDuplicate(name, d->serial);
    if (!dup.isEmpty() && QMessageBox::question(this, "Trùng tên", QString("Tên '%1' đang dùng cho máy %2. Vẫn đặt trùng?")
                                                                     .arg(name, dup)) != QMessageBox::Yes)
        return;
    Names::set(d->serial, name);
    refreshNames();
    log(QString("%1: %2 (toolclick & Coord tự cập nhật)").arg(d->serial, name.isEmpty() ? "đã xoá tên" : "đặt tên '" + name + "'"));
}

void MainWindow::refreshNames()
{
    for (Tile *t : m_tiles)
        t->refreshTitle();
    m_focus->refreshTitle();
    for (const auto &w : m_bigs)
        if (w)
            w->refreshTitle();
}

// ---------------------------------------------------------------- bố cục
int MainWindow::autoCols() const
{
    if (m_cols->value())
        return m_cols->value();
    const int avail = m_scroll->viewport()->width() - 10;
    return std::max(1, avail / (m_size->value() + 20));
}

void MainWindow::relayout()
{
    for (Tile *t : m_tiles)
        m_grid->removeWidget(t);
    const int c = m_lastCols = autoCols();
    const QString g = currentGroup();
    QStringList members;
    for (const auto &grp : m_groups)
        if (grp.first == g)
            members = grp.second;
    QStringList keys = m_tiles.keys();
    keys.sort();
    writeOrderFile(keys);
    int pos = 0;
    for (int i = 0; i < keys.size(); ++i) {
        Tile *t = m_tiles[keys[i]];
        t->setIndex(i + 1);
        if (m_onlyGroup->isChecked() && !g.isEmpty() && !members.contains(gkey(keys[i]))) {
            t->hide();
            continue;
        }
        t->show();
        m_grid->addWidget(t, pos / c, pos % c, Qt::AlignTop | Qt::AlignLeft);
        ++pos;
    }
}

bool MainWindow::eventFilter(QObject *o, QEvent *e)
{
    if (o == m_scroll->viewport()) {
        if (e->type() == QEvent::Resize && autoCols() != m_lastCols)
            QTimer::singleShot(0, this, &MainWindow::relayout);
        else if (e->type() == QEvent::Wheel && (static_cast<QWheelEvent *>(e)->modifiers() & Qt::ControlModifier)) {
            const int step = static_cast<QWheelEvent *>(e)->angleDelta().y() > 0 ? 20 : -20;
            m_size->setValue(m_size->value() + step);
            return true;
        }
    }
    return QMainWindow::eventFilter(o, e);
}

// ---------------------------------------------------------------- độ nét tự động + cỡ vẽ
void MainWindow::updateDisplaySizes()
{
    bool autoMode = m_quality->currentText() == kAuto;
    const qint64 now = nowMs();
    // luồng phụ khung lớn: theo cỡ khung lớn; khung lớn ẩn / đổi máy → tắt
    if (m_focusAux) {
        Device *fd = m_focus->device();
        ScreenView *fv = m_focus->view();
        if (!fd || fd->serial != m_focusAux->serial || !fv || !m_focus->isVisible()) {
            stopFocusAux();
        } else {
            const double dpr = fv->devicePixelRatioF();
            m_focusAux->dispW = int(fv->width() * dpr);
            m_focusAux->dispH = int(fv->height() * dpr);
            Quality want = forSerial(fd->serial, focusQuality(std::max(fv->width(), fv->height())));
            const bool upQ = want.maxSize > m_focusAux->quality().maxSize || want.fps > m_focusAux->quality().fps;
            if (want != m_focusAux->quality() && now - m_focusAuxSince > (upQ ? 800 : 5000)) {   // khung lớn đổi cỡ hẳn
                m_focusAuxSince = now;
                m_focusAux->restart(want);
            }
        }
    }
    const int n = m_devices.size();
    for (Device *d : m_devices) {
        QList<ScreenView *> views;
        if (m_tiles.contains(d->serial))
            views << m_tiles[d->serial]->view;
        if (m_focus->device() == d && m_focus->view() && !(m_focusAux && m_focusAux->serial == d->serial))
            views << m_focus->view();                   // có luồng phụ cho khung lớn → máy chính chỉ theo ô nhỏ
        for (const auto &w : m_bigs)
            if (w && w->device == d && w->isVisible())
                views << w->view;
        double dpr = 1.0;
        int w = 0, h = 0;
        for (ScreenView *v : views) {
            if (!v->isVisible() || v->visibleRegion().isEmpty())
                continue;
            dpr = std::max(dpr, v->devicePixelRatioF());
            w = std::max(w, v->width());
            h = std::max(h, v->height());
        }
        const int nw = int(w * dpr), nh = int(h * dpr);
        const int ow = d->dispW, oh = d->dispH;
        if ((nw == 0) != (ow == 0) || !ow || std::abs(nw - ow) > ow * 0.15 || std::abs(nh - oh) > oh * 0.15) {
            d->dispW = nw;                          // chỉ đổi khi khác hẳn → khung hình giữ cỡ ổn định
            d->dispH = nh;
            if (nw > ow || nh > oh)
                d->redrawSharper();                 // lên khung lớn: vẽ lại ngay cho nét, không chờ máy gửi hình mới
        }
        if (!autoMode || !d->wanted())
            continue;
        const int longSide = std::max(w, h);
        Quality want = autoTier(longSide, n);
        const Quality cur = d->quality();
        const bool wifi = Wifi::isWifiSerial(d->serial);
        if (longSide && cur != kIdle) {             // vùng đệm 15%: cỡ sát ngưỡng không đổi nét qua lại
            int curLim = -1, prevLim = 0;
            for (const Tier &t : kTiers) {
                if (t.q.maxSize == cur.maxSize) {
                    curLim = t.limit;
                    break;
                }
                prevLim = t.limit;
            }
            if (curLim > 0 && prevLim * 0.85 < longSide && longSide <= curLim * 1.15)
                want = autoTier(std::min(curLim, std::max(longSide, prevLim + 1)), n);
        }
        if (wifi && want != kIdle)
            want = wifiCap(want);
        if (want == cur) {
            m_autoSince.remove(d->serial);
            continue;
        }
        const int wMax = want.maxSize ? want.maxSize : 1 << 30, cMax = cur.maxSize ? cur.maxSize : 1 << 30;
        const bool up = std::make_pair(wMax, want.fps) > std::make_pair(cMax, cur.fps);

        auto it = m_autoSince.find(d->serial);
        if (it == m_autoSince.end() || it->first != want) {
            m_autoSince[d->serial] = {want, now};
            continue;
        }
        const qint64 wait = up ? 1500 : (want == kIdle ? 15000 : 8000);   // nâng nhanh, hạ chậm
        // đang được chạm / đồng bộ thao tác → KHÔNG mở lại phiên (mất điều khiển 1-2 giây); đợi tay rảnh
        if (now - d->lastInputMs < 5000)
            continue;
        if (now - it->second >= wait) {
            m_autoSince.remove(d->serial);
            d->restart(want);
            log(QString("%1: đổi nét %2 → %3 (%4 hình/s)").arg(label(d))
                    .arg(cur.maxSize ? QString("%1p").arg(cur.maxSize) : QString("gốc"))
                    .arg(want.maxSize ? QString("%1p").arg(want.maxSize) : QString("gốc")).arg(want.fps));
        }
    }
}

void MainWindow::updateStats()
{
    const qint64 now = nowMs();
    long long dec = 0, shown = 0;
    int visible = 0, gpu = 0;
    for (Device *d : m_devices) {
        dec += d->nDecoded;
        shown += d->nShown;
        if (d->dispW > 0)
            ++visible;
        if (d->gpu && d->wanted())
            ++gpu;
    }
    const double dt = std::max<qint64>(1, now - m_statsT) / 1000.0;
    const int lag = std::max(0, int((dt - 2.0) * 1000));
    const double rDec = (dec - m_statsDec) / dt, rShown = (shown - m_statsShown) / dt;
    m_statsT = now;
    m_statsDec = dec;
    m_statsShown = shown;
    const int drop = rDec < 1 ? 0 : std::max(0, 100 - int(rShown * 100 / rDec));
    m_stats->setText(QString("📊 %1 máy (%2 đang hiện) · nhận %3 hình/s · hiện %4 hình/s (bỏ %5%) · UI trễ %6ms%7%8")
                         .arg(m_devices.size()).arg(visible).arg(int(rDec)).arg(int(rShown)).arg(drop).arg(lag)
                         .arg(lag > 300 ? " ⚠" : "").arg(gpu ? QString(" · GPU %1").arg(gpu) : QString()));
}

void MainWindow::onInputDropped(Device *d, const QString &reason)
{
    const qint64 now = nowMs();
    if (now - m_dropWarned.value(d->serial, 0) > 3000) {
        m_dropWarned[d->serial] = now;
        log(QString("⚠ %1 KHÔNG nhận thao tác: %2").arg(label(d), reason));
    }
    if (m_tiles.contains(d->serial))
        m_tiles[d->serial]->flashWarn();
}

// ---------------------------------------------------------------- phát lệnh (đồng bộ)
QList<Device *> MainWindow::targets(Device *source) const
{
    if (m_sync->isChecked()) {
        QList<Device *> ts;
        for (Tile *t : m_tiles)
            if (t->check->isChecked())
                ts << t->device;
        if (source && !ts.contains(source))
            return {source};                       // máy ngoài nhóm: chỉ điều khiển riêng máy đó
        return ts;
    }
    if (source)
        return {source};
    return {};
}

void MainWindow::logTouch(Device *src, int action, double nx, double ny)
{
    // Coord "Ghi chạm" đọc file này: cú bấm từ PhoneWall đi thẳng vào Android, getevent trên máy không thấy
    if (!src || (action != ACTION_DOWN && action != ACTION_UP && action != ACTION_MOVE))
        return;
    // MOVE: ghi thưa (≤ 20 lần/giây) — Coord cần biết có kéo thật hay không để không ghi nhầm chạm thành vuốt
    static qint64 lastMove = 0;
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    if (action == ACTION_MOVE) {
        if (now - lastMove < 50)
            return;
        lastMove = now;
    }
    static QString path = QFileInfo(Names::file()).absolutePath() + "/touch_log.jsonl";
    QFile f(path);
    if (f.size() > 512 * 1024)
        f.remove();
    if (!f.open(QIODevice::Append))
        return;
    const QJsonObject o{{"serial", src->serial}, {"usb", Wifi::usbOf(src->serial)},
                        {"a", action == ACTION_DOWN ? "down" : action == ACTION_UP ? "up" : "move"}, {"x", nx}, {"y", ny},
                        {"t", double(now) / 1000.0}};
    f.write(QJsonDocument(o).toJson(QJsonDocument::Compact) + "\n");
}

// Sau 1 cú bấm đồng bộ: máy chính đổi hình mà máy khác đứng yên → hỏi máy đó đang hiện gì, ghi lý do vào log
void MainWindow::checkSyncResponse(Device *src, const QList<Device *> &devs)
{
    struct Snap { QPointer<Device> d; long long n; };
    QList<Snap> snaps;
    for (Device *d : devs)
        snaps << Snap{d, d->nDecoded};
    QPointer<Device> sp(src);
    const long long srcN = src->nDecoded;
    QPointer<MainWindow> self(this);
    QTimer::singleShot(1800, this, [self, sp, srcN, snaps] {
        if (!self || !sp || sp->nDecoded <= srcN)
            return;                                     // máy chính không đổi hình → không so được
        const qint64 now = nowMs();
        for (const Snap &s : snaps) {
            if (!s.d || s.d == sp || !s.d->wanted() || s.d->nDecoded > s.n)
                continue;
            if (now - self->m_syncWarned.value(s.d->serial, 0) < 15000)
                continue;
            self->m_syncWarned[s.d->serial] = now;
            if (self->m_tiles.contains(s.d->serial))
                self->m_tiles[s.d->serial]->flashWarn();
            const QString serial = s.d->serial, name = self->label(s.d);
            std::thread([self, serial, name] {
                const QString out = Adb::shell(serial,
                    "dumpsys power | grep -m1 -E 'mWakefulness='; dumpsys window | grep -m1 -E 'mCurrentFocus='; "
                    "dumpsys window | grep -m1 -E 'isStatusBarKeyguard=|mShowingLockscreen=|KeyguardController'", 10000);
                const QString o = out.toLower();
                QString why;
                if (out.trimmed().isEmpty())
                    why = "adb không trả lời (máy đang rớt kết nối?)";
                else if (o.contains("wakefulness=asleep") || o.contains("wakefulness=dozing"))
                    why = "màn hình máy đang NGỦ (tắt hẳn) → bấm ☀ Bật màn hình + mở khóa";
                else if (o.contains("gametools") || o.contains("game.gos"))
                    why = "đang bật KHÓA CHẠM của Game Booster → kéo ổ khóa, tắt 'Khóa màn hình tự động' trong Cài đặt Game Booster";
                else if (o.contains("application not responding") || o.contains("application error"))
                    why = "game bị TREO (hộp thoại 'không phản hồi')";
                else if (o.contains("keyguard") && o.contains("mcurrentfocus") && (o.contains("statusbar") || o.contains("notificationshade")))
                    why = "đang ở MÀN HÌNH KHÓA hoặc thanh thông báo đang kéo xuống";
                else {
                    QRegularExpressionMatch m = QRegularExpression("mCurrentFocus=Window\\{\\S+ u\\d+ ([^}\\s]+)").match(out);
                    const QString win = m.hasMatch() ? m.captured(1).remove('}') : QString("?");
                    why = "hình không đổi sau cú bấm (cửa sổ đang mở: " + win.left(80) +
                          ") — máy chậm/khác màn hình với máy chính, hoặc cú bấm rơi vào chỗ trống";
                }
                if (self)
                    self->logAsync(QString("⚠ %1 không phản ứng khi bấm đồng bộ: %2").arg(name, why));
            }).detach();
        }
    });
}

void MainWindow::dispatchTouch(Device *src, int action, double nx, double ny)
{
    logTouch(src, action, nx, ny);
    if (!m_sync->isChecked())
        Device::markHot(src, 2000);                     // đang bấm 1 máy → các ô khác vẽ thưa 2 giây
    const QList<Device *> ts = targets(src);
    if (action == ACTION_UP && ts.size() > 1 && ts.contains(src))
        checkSyncResponse(src, ts);
    if (!m_smart || !m_smart->isChecked() || ts.size() < 2) {
        for (Device *d : ts)
            d->touch(action, nx, ny);
        return;
    }
    // Click theo nút: giữ thao tác lại tới khi biết là chạm (→ tìm nút) hay vuốt / giữ lâu (→ toạ độ như cũ)
    if (action == ACTION_DOWN) {
        if (m_gest.active && !m_gest.decided)
            flushGesture();
        m_gest = Gesture();
        m_gest.active = true;
        m_gest.id = ++m_gestSeq;
        m_gest.src = src;
        m_gest.devs = ts;
        m_gest.buf << TouchEv{action, nx, ny};
        m_gest.x0 = nx;
        m_gest.y0 = ny;
        const int id = m_gest.id;
        QTimer::singleShot(450, this, [this, id] {      // giữ lâu → không phải chạm
            if (m_gest.active && m_gest.id == id && !m_gest.decided)
                flushGesture();
        });
        return;
    }
    if (!m_gest.active || m_gest.src != src) {
        for (Device *d : ts)
            d->touch(action, nx, ny);
        return;
    }
    if (m_gest.decided) {                               // đang vuốt: phát thẳng theo toạ độ
        for (Device *d : m_gest.devs)
            d->touch(action, nx, ny);
        if (action == ACTION_UP)
            m_gest.active = false;
        return;
    }
    m_gest.buf << TouchEv{action, nx, ny};
    if (action == ACTION_MOVE) {
        if (std::hypot(nx - m_gest.x0, ny - m_gest.y0) > 0.03)
            flushGesture();
        return;
    }
    if (action == ACTION_UP) {
        m_gest.active = false;
        smartTap(src, m_gest.devs, m_gest.x0, m_gest.y0);
    }
}

void MainWindow::flushGesture()
{
    m_gest.decided = true;
    for (const TouchEv &e : m_gest.buf)
        for (Device *d : m_gest.devs)
            d->touch(e.action, e.nx, e.ny);
    m_gest.buf.clear();
}

void MainWindow::smartTap(Device *src, const QList<Device *> &devs, double nx, double ny)
{
    struct Job { QPointer<Device> d; QString serial, name; };
    QList<Job> jobs;
    for (Device *d : devs)
        jobs << Job{d, d->serial, label(d)};
    QPointer<Device> srcP(src);
    const QString srcSerial = src->serial;
    QPointer<MainWindow> self(this);
    auto tapOn = [self](QPointer<Device> d, double x, double y) {
        QMetaObject::invokeMethod(qApp, [self, d, x, y] {
            if (!self || !d)
                return;
            d->touch(ACTION_DOWN, x, y);
            d->touch(ACTION_UP, x, y);
        }, Qt::QueuedConnection);
    };
    std::thread([self, jobs, srcP, srcSerial, nx, ny, tapOn] {
        // đọc màn hình mọi máy CÙNG LÚC (trước khi bấm) → máy chính bấm xong mới đổi màn hình
        QHash<QString, Smart::Screen> screens;
        std::mutex mtx;
        std::vector<std::thread> ts;
        for (const Job &j : jobs) {
            const QString serial = j.serial;
            ts.emplace_back([&screens, &mtx, serial] {
                Smart::Screen sc = Smart::read(serial);
                std::lock_guard<std::mutex> l(mtx);
                screens[serial] = sc;
            });
        }
        for (auto &t : ts)
            t.join();
        const Smart::Target target = Smart::describe(screens.value(srcSerial), nx, ny);
        tapOn(srcP, nx, ny);                            // máy chính: đúng chỗ đã bấm
        if (!target.found) {
            for (const Job &j : jobs)
                if (j.serial != srcSerial)
                    tapOn(j.d, nx, ny);
            if (self)
                self->logAsync("🎯 " + target.why + " → click theo toạ độ");
            return;
        }
        int byNode = 0;
        QStringList miss;
        for (const Job &j : jobs) {
            if (j.serial == srcSerial)
                continue;
            const Smart::Screen sc = screens.value(j.serial);
            const auto pos = Smart::locate(sc, target);
            if (pos) {
                tapOn(j.d, pos->x(), pos->y());
                ++byNode;
            } else {
                tapOn(j.d, nx, ny);                     // không thấy nút → theo toạ độ
                miss << j.name + (sc.ok ? QString() : QString(" (%1)").arg(sc.err));
                if (sc.ok && self)                      // ghi màn hình máy lệch để dò nguyên nhân
                    Smart::saveDebug(j.serial, j.name, sc, target);
            }
        }
        if (self) {
            QString msg = QString("🎯 \"%1\": %2 máy bấm theo nút").arg(target.label()).arg(byNode);
            if (!miss.isEmpty())
                msg += QString(", %1 máy không thấy nút → theo toạ độ: %2%3").arg(miss.size())
                           .arg(miss.mid(0, 8).join(", "), miss.size() > 8 ? " ..." : "");
            self->logAsync(msg);
        }
    }).detach();
}

void MainWindow::dispatchKey(Device *src, int keycode, int meta)
{
    for (Device *d : targets(src))
        d->key(keycode, meta);
}

void MainWindow::dispatchText(Device *src, const QString &text)
{
    bool ascii = std::all_of(text.begin(), text.end(), [](QChar c) { return c.unicode() < 128; });
    for (Device *d : targets(src)) {
        if (ascii)
            d->text(text);
        else
            d->setClipboard(text, true);           // tiếng Việt / ký tự đặc biệt: dán qua clipboard
    }
}

void MainWindow::pasteToPhone()
{
    const QString text = QApplication::clipboard()->text();
    if (text.isEmpty()) {
        log("Clipboard PC đang trống");
        return;
    }
    const auto ts = targets(m_active);
    if (ts.isEmpty()) {
        log("Hãy click chọn 1 máy trước");
        return;
    }
    for (Device *d : ts)
        d->setClipboard(text, true);
    log(QString("Đã dán %1 ký tự vào %2 máy").arg(text.size()).arg(ts.size()));
}

void MainWindow::copyFromPhone(int key)
{
    if (!m_active) {
        log("Hãy click chọn 1 máy trước");
        return;
    }
    m_active->getClipboard(key);
}

bool MainWindow::handleKey(QKeyEvent *e, Device *dev)
{
    if (!dev)
        dev = m_active;
    if (!dev)
        return false;
    const bool ctrl = e->modifiers() & Qt::ControlModifier;
    const int k = e->key();
    if (ctrl && k == Qt::Key_V)
        pasteToPhone();
    else if (ctrl && k == Qt::Key_C)
        copyFromPhone(COPY_KEY_COPY);
    else if (ctrl && k == Qt::Key_X)
        copyFromPhone(COPY_KEY_CUT);
    else if (ctrl && k == Qt::Key_A)
        dispatchKey(dev, KEY_A, 0x1000 | 0x2000);
    else {
        static const QHash<int, int> special = {
            {Qt::Key_Return, KEY_ENTER}, {Qt::Key_Enter, KEY_ENTER}, {Qt::Key_Backspace, KEY_DEL},
            {Qt::Key_Delete, KEY_FDEL}, {Qt::Key_Left, KEY_LEFT}, {Qt::Key_Right, KEY_RIGHT},
            {Qt::Key_Up, KEY_UP}, {Qt::Key_Down, KEY_DOWN}, {Qt::Key_Tab, KEY_TAB}, {Qt::Key_Escape, KEY_BACK}};
        if (special.contains(k))
            dispatchKey(dev, special.value(k));
        else if (!e->text().isEmpty() && e->text().at(0).isPrint())
            dispatchText(dev, e->text());
        else
            return false;
    }
    return true;
}

// ---------------------------------------------------------------- nhóm
QString MainWindow::currentGroup() const
{
    const int i = m_groupCombo->currentIndex();
    return i > 0 ? m_groupCombo->itemData(i).toString() : QString();
}

QString MainWindow::groupOf(const QString &serial) const
{
    const QString k = gkey(serial);
    for (const auto &g : m_groups)
        if (g.second.contains(k))
            return g.first;
    return {};
}

QString MainWindow::groupColor(const QString &name) const
{
    for (int i = 0; i < m_groups.size(); ++i)
        if (m_groups[i].first == name)
            return kGroupColors[i % kGroupColors.size()];
    return "#999";
}

void MainWindow::reloadGroupCombo(const QString &select)
{
    m_groupCombo->blockSignals(true);
    m_groupCombo->clear();
    m_groupCombo->addItem("— Không chọn nhóm —", QString());
    for (int i = 0; i < m_groups.size(); ++i) {
        const auto &g = m_groups[i];
        const QString lbl = i < 9 ? QString("%1. %2 (%3 máy)").arg(i + 1).arg(g.first).arg(g.second.size())
                                  : QString("%1 (%2 máy)").arg(g.first).arg(g.second.size());
        QPixmap pm(12, 12);
        pm.fill(QColor(groupColor(g.first)));
        m_groupCombo->addItem(QIcon(pm), lbl, g.first);
    }
    const int idx = select.isEmpty() ? 0 : m_groupCombo->findData(select);
    m_groupCombo->setCurrentIndex(std::max(idx, 0));
    m_groupCombo->blockSignals(false);
    for (auto it = m_tiles.begin(); it != m_tiles.end(); ++it) {
        const QString g = groupOf(it.key());
        it.value()->setGroup(g, groupColor(g));
    }
    groupSelected();
}

void MainWindow::groupSelected()
{
    const QString g = currentGroup();
    if (!g.isEmpty()) {
        QStringList members;
        for (const auto &grp : m_groups)
            if (grp.first == g)
                members = grp.second;
        int online = 0;
        for (auto it = m_tiles.begin(); it != m_tiles.end(); ++it) {
            const bool in = members.contains(gkey(it.key()));
            it.value()->check->setChecked(in);
            online += in;
        }
        m_sync->setChecked(true);
        log(QString("Điều khiển nhóm '%1': %2/%3 máy đang kết nối").arg(g).arg(online).arg(members.size()));
        QStringList sorted = members;
        sorted.sort();
        bool picked = false;
        for (const QString &s : sorted) {
            for (const QString &k : serials())
                if (gkey(k) == s) {
                    setActive(m_devices[k]);
                    picked = true;
                    break;
                }
            if (picked)
                break;
        }
    } else {
        checkAll(true);
        m_sync->setChecked(false);
    }
    relayout();
}

QStringList MainWindow::checkedSerials() const
{
    QStringList out;
    for (auto it = m_tiles.begin(); it != m_tiles.end(); ++it)
        if (it.value()->check->isChecked())
            out << gkey(it.key());                  // máy WiFi lưu vào nhóm bằng serial USB
    out.sort();
    return out;
}

void MainWindow::createGroup()
{
    const QStringList members = checkedSerials();
    if (members.isEmpty()) {
        log("Hãy tick các máy muốn cho vào nhóm trước");
        return;
    }
    bool ok = false;
    const QString name = QInputDialog::getText(this, "Tạo nhóm", QString("Tên nhóm cho %1 máy đang tick:").arg(members.size()),
                                               QLineEdit::Normal, QString("Nhóm %1").arg(m_groups.size() + 1), &ok).trimmed();
    if (!ok || name.isEmpty())
        return;
    for (const auto &g : m_groups)
        if (g.first == name && QMessageBox::question(this, "Trùng tên", QString("Nhóm '%1' đã có. Ghi đè?").arg(name)) != QMessageBox::Yes)
            return;
    for (int i = m_groups.size() - 1; i >= 0; --i) {          // mỗi máy chỉ thuộc 1 nhóm
        QStringList &m = m_groups[i].second;
        for (const QString &s : members)
            m.removeAll(s);
        if (m.isEmpty() && m_groups[i].first != name)
            m_groups.removeAt(i);
    }
    bool replaced = false;
    for (auto &g : m_groups)
        if (g.first == name) {
            g.second = members;
            replaced = true;
        }
    if (!replaced)
        m_groups.append({name, members});
    Groups::save(m_groups);
    reloadGroupCombo(name);
    log(QString("Đã tạo nhóm '%1' gồm %2 máy").arg(name).arg(members.size()));
}

void MainWindow::updateGroup()
{
    const QString g = currentGroup();
    if (g.isEmpty()) {
        log("Chọn 1 nhóm trước rồi tick lại các máy");
        return;
    }
    const QStringList members = checkedSerials();
    if (members.isEmpty()) {
        log("Không có máy nào được tick");
        return;
    }
    for (int i = m_groups.size() - 1; i >= 0; --i) {
        if (m_groups[i].first == g)
            continue;
        for (const QString &s : members)
            m_groups[i].second.removeAll(s);
        if (m_groups[i].second.isEmpty())
            m_groups.removeAt(i);
    }
    for (auto &grp : m_groups)
        if (grp.first == g) {
            QStringList keep = members;
            QSet<QString> onlineKeys;
            for (const QString &k : m_tiles.keys())
                onlineKeys.insert(gkey(k));
            for (const QString &s : grp.second)
                if (!onlineKeys.contains(s) && !keep.contains(s))
                    keep << s;                      // giữ máy đang offline
            keep.sort();
            grp.second = keep;
        }
    Groups::save(m_groups);
    reloadGroupCombo(g);
    log(QString("Nhóm '%1' đã cập nhật").arg(g));
}

void MainWindow::deleteGroup()
{
    const QString g = currentGroup();
    if (g.isEmpty()) {
        log("Chọn nhóm cần xoá ở ô Nhóm");
        return;
    }
    if (QMessageBox::question(this, "Xoá nhóm", QString("Xoá nhóm '%1'?").arg(g)) != QMessageBox::Yes)
        return;
    for (int i = 0; i < m_groups.size(); ++i)
        if (m_groups[i].first == g) {
            m_groups.removeAt(i);
            break;
        }
    Groups::save(m_groups);
    reloadGroupCombo();
    log(QString("Đã xoá nhóm '%1'").arg(g));
}

// ---------------------------------------------------------------- đóng
void MainWindow::closeEvent(QCloseEvent *e)
{
    QSettings st("PhoneWall", "PhoneWall");
    if (m_focus->isVisible()) {
        QVariantList v;
        for (int s : m_splitter->sizes())
            v << s;
        st.setValue("splitter", v);
    }
    m_quit = true;
    if (m_focusAux) {
        Device *a = m_focusAux;
        m_focusAux = nullptr;
        disconnect(a, nullptr, nullptr, nullptr);
        a->stop();
        delete a;
    }
    if (m_hotplugThread.joinable())
        m_hotplugThread.join();
    if (m_netThread.joinable())
        m_netThread.join();
    if (m_wifiThread.joinable())
        m_wifiThread.join();
    if (m_netWindow)
        m_netWindow->close();
    std::vector<std::thread> stoppers;              // dừng các máy song song (đóng nhanh)
    for (Device *d : m_devices)
        stoppers.emplace_back([d] { d->stop(); });
    for (auto &t : stoppers)
        t.join();
    QMainWindow::closeEvent(e);
}

// =====================================================================================
// Công cụ: cài APK, gửi file, kiểm tra, khởi động lại, SocksDroid, Mạng USB
// =====================================================================================
void MainWindow::logAsync(const QString &msg)
{
    QPointer<MainWindow> self(this);
    QMetaObject::invokeMethod(qApp, [self, msg] { if (self) self->log(msg); }, Qt::QueuedConnection);
}

QStringList MainWindow::serials() const
{
    QStringList k = m_tiles.keys();
    k.sort();
    return k;
}

bool MainWindow::isTicked(const QString &serial) const
{
    return m_tiles.contains(serial) && m_tiles.value(serial)->check->isChecked();
}

void MainWindow::setNetAuto(bool on)
{
    m_netAuto = on;
    QSettings("PhoneWall", "PhoneWall").setValue("net_auto_reconnect", on ? "true" : "false");
}

void MainWindow::runBatch(const QString &title, const QList<Device *> &devs, Job job, int parallel, DoneFn onDone,
                          double delaySec, FinishFn onFinish)
{
    if (devs.isEmpty())
        return;
    const int total = devs.size();
    QHash<Device *, QString> names;                        // tên lấy sẵn ở luồng chính
    for (Device *d : devs)
        names[d] = label(d);
    log(QString("%1: bắt đầu trên %2 máy...").arg(title).arg(total));
    ++m_batchRunning;
    QPointer<MainWindow> self(this);
    std::thread([self, this, title, devs, job, parallel, onDone, delaySec, total, names, onFinish] {
        std::mutex mtx;
        int next = 0, done = 0, okN = 0;
        QStringList fails;
        QMap<QString, QStringList> failBy;                 // gom máy lỗi theo lý do
        auto worker = [&] {
            while (true) {
                Device *d;
                {
                    std::lock_guard<std::mutex> l(mtx);
                    if (next >= total)
                        return;
                    d = devs[next++];
                }
                Outcome r;
                try {
                    r = job(d);
                } catch (const std::exception &e) {
                    r = {false, QString::fromStdString(e.what())};
                }
                int k;
                {
                    std::lock_guard<std::mutex> l(mtx);
                    k = ++done;
                    okN += r.first;
                    if (!r.first) {
                        fails << names.value(d);
                        failBy[r.second.left(70)] << names.value(d);
                    }
                }
                const QString line = QString("[%1/%2] %3: %4 %5").arg(k).arg(total).arg(names.value(d), r.first ? "✔" : "✘", r.second);
                QMetaObject::invokeMethod(qApp, [self, onDone, d, r, line] {
                    if (!self)
                        return;
                    self->log(line);
                    if (onDone)
                        onDone(d, r);
                }, Qt::QueuedConnection);
            }
        };
        const int n = std::max(1, std::min(parallel, total));
        std::vector<std::thread> ts;
        for (int i = 0; i < n; ++i) {
            ts.emplace_back(worker);
            if (delaySec > 0 && i < n - 1)
                std::this_thread::sleep_for(std::chrono::milliseconds(int(delaySec * 1000)));
        }
        for (auto &t : ts)
            t.join();
        QString summary = QString("%1: xong %2/%3 máy").arg(title).arg(okN).arg(total);
        for (auto it = failBy.begin(); it != failBy.end(); ++it)
            summary += QString("\n   ✘ %1 (%2 máy): %3%4").arg(it.key()).arg(it.value().size())
                           .arg(it.value().mid(0, 12).join(", "), it.value().size() > 12 ? " ..." : "");
        QMetaObject::invokeMethod(qApp, [self, summary, onFinish, okN, total] {
            if (!self)
                return;
            self->log(summary);
            --self->m_batchRunning;
            if (onFinish)
                onFinish(okN, total, summary);
        }, Qt::QueuedConnection);
    }).detach();
}

QList<Device *> MainWindow::tickedDevices()
{
    QList<Device *> out;
    for (const QString &s : serials())
        if (isTicked(s))
            out << m_devices.value(s);
    if (out.isEmpty())
        log("Chưa tick máy nào");
    return out;
}

QList<Device *> MainWindow::pickTargets(Device *source, const QString &what)
{
    if (!source)
        source = m_active;
    QList<Device *> ticked;                              // máy đang tick (không cần bật Đồng bộ)
    for (const QString &s : serials())
        if (isTicked(s))
            ticked << m_devices.value(s);
    QList<Device *> devs = targets(source);
    if (!m_sync->isChecked() && ticked.size() > 1) {
        QMessageBox box(QMessageBox::Question, "Chọn máy", what, QMessageBox::NoButton, this);
        QPushButton *all = box.addButton(QString("Tất cả %1 máy đang tick").arg(ticked.size()), QMessageBox::AcceptRole);
        QPushButton *one = source ? box.addButton("Chỉ máy " + label(source), QMessageBox::AcceptRole) : nullptr;
        box.addButton("Huỷ", QMessageBox::RejectRole);
        box.setDefaultButton(all);
        box.exec();
        if (box.clickedButton() == all)
            return ticked;
        if (one && box.clickedButton() == one)
            return {source};
        return {};
    }
    if (devs.isEmpty()) {
        log("Hãy click chọn 1 máy trước (hoặc tick các máy)");
        return {};
    }
    if (devs.size() > 1) {
        QStringList names;
        for (int i = 0; i < std::min<int>(8, devs.size()); ++i)
            names << label(devs[i]);
        if (QMessageBox::question(this, "Xác nhận", QString("%1\n\nTrên %2 máy: %3%4").arg(what).arg(devs.size())
                                                        .arg(names.join(", "), devs.size() > 8 ? " ..." : "")) != QMessageBox::Yes)
            return {};
    }
    return devs;
}

void MainWindow::handleDrop(Device *source, const QStringList &paths)
{
    QStringList apks, others;
    for (const QString &p : paths)
        (Tools::isApk(p) ? apks : others) << p;
    if (!apks.isEmpty())
        installApks(source, apks);
    if (!others.isEmpty())
        pushPaths(source, others);
}

void MainWindow::dragEnterEvent(QDragEnterEvent *e)
{
    if (e->mimeData()->hasUrls())
        e->acceptProposedAction();
}

void MainWindow::dropEvent(QDropEvent *e)
{
    const QStringList paths = localPaths(e->mimeData());
    if (!paths.isEmpty()) {
        e->acceptProposedAction();
        handleDrop(m_active, paths);
    }
}

void MainWindow::installApks(Device *source, const QStringList &files)
{
    QStringList names;
    for (const QString &f : files)
        names << QFileInfo(f).fileName();
    const QList<Device *> devs = pickTargets(source, "Cài " + names.join(", ") + "?");
    if (devs.isEmpty())
        return;
    installApksOn(devs, files);
}

void MainWindow::installApksOn(const QList<Device *> &devs, const QStringList &files)
{
    QStringList names;
    for (const QString &f : files)
        names << QFileInfo(f).fileName();
    qint64 total = 0;
    for (const QString &f : files)
        total += QFileInfo(f).size();
    // file to (> 300MB): cài 2 máy một lúc cho cáp/hub USB không nghẽn (4 máy × 1GB dễ quá giờ)
    const int parallel = total > 300LL * 1048576 ? 2 : 4;
    if (parallel < 4)
        log(QString("File lớn %1 MB → cài lần lượt 2 máy một lúc, mỗi máy có thể mất vài phút").arg(total / 1048576));
    // nhiều file .apk mà có file "split_..." / "config.xxx" → là CÁC MẢNH của 1 app: phải cài chung 1 lần
    QStringList apks, others;
    bool hasSplit = false;
    for (const QString &f : files) {
        const QString n = QFileInfo(f).fileName().toLower();
        if (n.endsWith(".apk")) {
            apks << f;
            hasSplit = hasSplit || n.startsWith("split_") || n.startsWith("config.") || n.contains(".config.");
        } else {
            others << f;
        }
    }
    const bool together = hasSplit && apks.size() > 1;
    if (together)
        log(QString("%1 file APK là các mảnh của 1 app → cài chung 1 lần").arg(apks.size()));
    const QString title = "Cài " + names.join(", ");
    auto job = [files, apks, others, together](Device *d) -> Outcome {
        bool ok = true;
        QStringList msgs;
        if (together) {
            Outcome r = Tools::installSplit(d->serial, apks);
            ok = r.first;
            msgs << r.second;
        }
        for (const QString &f : together ? others : files) {
            Outcome r = Tools::installPackage(d->serial, f);
            ok = ok && r.first;
            msgs << (files.size() > 1 ? QFileInfo(f).fileName() + ": " + r.second : r.second);
        }
        return {ok, msgs.join(" | ")};
    };
    // máy có bản app cũ KHÁC CHỮ KÝ (vd bản CH Play vs bản APKPure) → gom lại, hỏi gỡ rồi cài lại
    auto incompatible = std::make_shared<QList<QPair<QPointer<Device>, QString>>>();
    auto onDone = [incompatible](Device *d, Outcome r) {
        QRegularExpressionMatch m = QRegularExpression("\\{pkg=([A-Za-z0-9_.]+)\\}").match(r.second);
        if (!r.first && m.hasMatch())
            incompatible->append({QPointer<Device>(d), m.captured(1)});
    };
    runBatch(title, devs, job, parallel, onDone, 0, [this, title, job, parallel, incompatible](int okN, int totalN, const QString &summary) {
        // cài xong: hiện hộp thông báo + nháy biểu tượng trên thanh taskbar
        QApplication::alert(this);
        if (!incompatible->isEmpty()) {
            QList<Device *> again;
            QHash<Device *, QString> pkgOf;
            for (const auto &e : *incompatible)
                if (e.first) {
                    again << e.first;
                    pkgOf[e.first] = e.second;
                }
            if (!again.isEmpty() && QMessageBox::question(this, "App cũ khác chữ ký",
                    QString("%1 máy đang có bản app cũ KHÁC NGUỒN (khác chữ ký: %2) nên không cài đè được.\n\n"
                            "Gỡ bản cũ rồi cài lại trên các máy này?\n"
                            "⚠ Gỡ app = mất dữ liệu / cài đặt của app đó trên máy (vd proxy đã điền).")
                        .arg(again.size()).arg(pkgOf.value(again.first()))) == QMessageBox::Yes) {
                runBatch(title + " (gỡ bản cũ rồi cài lại)", again, [job, pkgOf](Device *d) -> Outcome {
                    Adb::run(d->serial, {"uninstall", pkgOf.value(d)}, 60000);
                    return job(d);
                }, parallel, {}, 0, [this](int ok2, int total2, const QString &sum2) {
                    QApplication::alert(this);
                    auto *b = new QMessageBox(ok2 == total2 ? QMessageBox::Information : QMessageBox::Warning,
                                              "Cài lại xong", sum2, QMessageBox::Ok, this);
                    b->setAttribute(Qt::WA_DeleteOnClose);
                    b->setModal(false);
                    b->show();
                });
                return;
            }
        }
        auto *box = new QMessageBox(okN == totalN ? QMessageBox::Information : QMessageBox::Warning,
                                    okN == totalN ? "Cài xong" : "Cài xong — có máy lỗi", summary, QMessageBox::Ok, this);
        box->setAttribute(Qt::WA_DeleteOnClose);
        box->setModal(false);
        box->show();
    });
}

QString MainWindow::askRemoteDir(const QStringList &paths)
{
    static const QStringList media = {"jpg", "jpeg", "png", "gif", "webp", "mp4", "mov", "mkv", "3gp", "heic"};
    bool allMedia = true;
    for (const QString &p : paths)
        allMedia = allMedia && media.contains(QFileInfo(p).suffix().toLower());
    QStringList items;
    for (const auto &d : kPushDirs)
        items << d.first;
    items << "Thư mục khác...";
    bool ok = false;
    const QString choice = QInputDialog::getItem(this, "Gửi vào đâu?", "Thư mục trên điện thoại:", items, allMedia ? 1 : 0, false, &ok);
    if (!ok)
        return {};
    for (const auto &d : kPushDirs)
        if (d.first == choice)
            return d.second;
    const QString text = QInputDialog::getText(this, "Thư mục khác", "Đường dẫn trên máy:", QLineEdit::Normal, "/sdcard/", &ok).trimmed();
    return ok && text.startsWith('/') ? text : QString();
}

void MainWindow::pushPaths(Device *source, const QStringList &paths)
{
    const QString remote = askRemoteDir(paths);
    if (remote.isEmpty())
        return;
    QStringList names;
    for (const QString &p : paths)
        names << QFileInfo(QDir::cleanPath(p)).fileName();
    const QList<Device *> devs = pickTargets(source, QString("Gửi %1 vào %2?").arg(names.join(", "), remote));
    if (devs.isEmpty())
        return;
    pushPathsOn(devs, paths, remote);
}

void MainWindow::pushPathsOn(const QList<Device *> &devs, const QStringList &paths, const QString &remote)
{
    QStringList names;
    for (const QString &p : paths)
        names << QFileInfo(QDir::cleanPath(p)).fileName();
    runBatch("Gửi " + names.join(", "), devs, [paths, remote](Device *d) -> Outcome {
        bool ok = true;
        QStringList msgs;
        for (const QString &p : paths) {
            Outcome r = Tools::pushPath(d->serial, p, remote);
            ok = ok && r.first;
            msgs << r.second;
        }
        return {ok, msgs.join(" | ")};
    }, 4);
}

void MainWindow::uninstallDialog()
{
    if (!m_active) {
        log("Hãy click chọn 1 máy trước");
        return;
    }
    const QStringList pkgs = Tools::userPackages(m_active->serial);
    if (pkgs.isEmpty()) {
        log("Máy không có app nào do người dùng cài");
        return;
    }
    bool ok = false;
    const QString pkg = QInputDialog::getItem(this, "Gỡ app", QString("App đã cài trên %1:").arg(label(m_active)), pkgs, 0, true, &ok).trimmed();
    if (!ok || pkg.isEmpty())
        return;
    const QList<Device *> devs = pickTargets(m_active, QString("Gỡ app %1?").arg(pkg));
    if (devs.isEmpty())
        return;
    runBatch("Gỡ " + pkg, devs, [pkg](Device *d) { return Tools::uninstall(d->serial, pkg); }, 4);
}

void MainWindow::exportAppDialog()
{
    if (!m_active) {
        log("Hãy click chọn 1 máy trước (máy có app cần lấy)");
        return;
    }
    Device *src = m_active;
    const QStringList pkgs = Tools::userPackages(src->serial);
    if (pkgs.isEmpty()) {
        log("Máy không có app nào do người dùng cài");
        return;
    }
    bool ok = false;
    const QString pkg = QInputDialog::getItem(this, "Xuất app", QString("Chọn app trên %1 (gõ để tìm):").arg(label(src)),
                                              pkgs, 0, true, &ok).trimmed();
    if (!ok || pkg.isEmpty())
        return;
    QSettings st("PhoneWall", "PhoneWall");
    QString dir = st.value("export_apk_dir", QDir::homePath() + "/Documents/PhoneWall_APK").toString();
    dir = QFileDialog::getExistingDirectory(this, "Lưu file app vào thư mục", dir);
    if (dir.isEmpty())
        return;
    st.setValue("export_apk_dir", dir);
    log(QString("📤 Đang lấy %1 từ %2 (game to + OBB có thể mất vài phút)...").arg(pkg, label(src)));
    QPointer<MainWindow> self(this);
    runBatch("Xuất app " + pkg, {src}, [pkg, dir](Device *d) { return Tools::exportApp(d->serial, pkg, dir); }, 1,
             [self, src](Device *, Outcome r) {
                 if (!self || !r.first)
                     return;
                 const QString path = r.second.section(" (", 0, 0);
                 self->log("📤 Đã lưu: " + path + "  → chép file này sang PC khác, hoặc kéo thả vào ô máy để cài");
                 QList<Device *> targets;
                 for (const QString &s : self->serials())
                     if (self->isTicked(s) && self->m_devices.value(s) && self->m_devices.value(s) != src)
                         targets << self->m_devices.value(s);
                 if (!QFileInfo(path).isFile())
                     return;
                 if (!targets.isEmpty()) {
                     if (QMessageBox::question(self, "Cài sang máy khác",
                                               QString("Đã lưu %1.\n\nCài luôn cho %2 máy đang tick?")
                                                   .arg(QFileInfo(path).fileName()).arg(targets.size())) == QMessageBox::Yes)
                         self->installApksOn(targets, {path});
                 } else {
                     self->log("   (muốn cài sang máy khác: tick các máy đó rồi 📦 → ✅ Cài APK cho TẤT CẢ máy đang tick → chọn file trên)");
                 }
             });
}

void MainWindow::proxyDialog()
{
    if (m_tiles.isEmpty()) {
        log("Chưa có máy nào");
        return;
    }
    ProxyDialog dlg(this);
    if (dlg.exec() != QDialog::Accepted)
        return;
    const auto plan = dlg.plan();
    const bool start = dlg.autoStart(), pause = dlg.pauseVideo(), delUsed = dlg.deleteUsed();
    const QString file = dlg.filePath();
    QHash<QString, Tools::Proxy> bySerial;
    QList<Device *> devs;
    for (const auto &pp : plan)
        if (Device *d = m_devices.value(pp.first)) {
            bySerial[pp.first] = pp.second;
            devs << d;
        }
    if (m_sync->isChecked())
        log("⚠ Đang điền proxy: đừng bấm vào các máy (chế độ Đồng bộ sẽ làm lệch thao tác)");
    QHash<QString, QString> names;
    for (Device *d : devs)
        names[d->serial] = label(d);
    QPointer<MainWindow> self(this);
    runBatch("Điền proxy SocksDroid", devs, [self, bySerial, names, start, pause, delUsed, file](Device *d) -> Outcome {
        const Tools::Proxy p = bySerial.value(d->serial);
        const QString name = names.value(d->serial);
        const bool wasRunning = d->wanted();
        if (pause && wasRunning) {
            emit d->status("⏸ Tạm dừng hình - đang điền proxy...");
            d->stop();
        }
        Outcome r = Tools::fillSocksDroid(d->serial, p, start, [self, name](const QString &m) {
            if (self)
                self->logAsync("   " + name + ": " + m);
        });
        if (pause && wasRunning)
            d->start();
        if (r.first) {
            Tools::saveProxyAssignment(d->serial, name, p);
            if (delUsed && Tools::consumeProxyLine(file, p, name))
                r.second += " · đã xoá dòng khỏi file";
        }
        return r;
    }, dlg.parallel());
}

void MainWindow::checkDevices()
{
    const QList<Device *> devs = tickedDevices();
    if (devs.isEmpty())
        return;
    log(QString("🩺 Đang kiểm tra %1 máy...").arg(devs.size()));
    QHash<Device *, QString> names;
    QHash<Device *, bool> ready;
    for (Device *d : devs) {
        names[d] = label(d);
        ready[d] = d->controlReady();
    }
    QPointer<MainWindow> self(this);
    std::thread([self, devs, names, ready] {
        QHash<Device *, Tools::DiagInfo> infos;
        std::mutex mtx;
        int next = 0;
        auto worker = [&] {
            while (true) {
                Device *d;
                {
                    std::lock_guard<std::mutex> l(mtx);
                    if (next >= devs.size())
                        return;
                    d = devs[next++];
                }
                Tools::DiagInfo inf = Tools::diagnose(d->serial);
                std::lock_guard<std::mutex> l(mtx);
                infos[d] = inf;
            }
        };
        std::vector<std::thread> ts;
        for (int i = 0; i < std::min<int>(8, devs.size()); ++i)
            ts.emplace_back(worker);
        for (auto &t : ts)
            t.join();
        QStringList problems;
        int okN = 0;
        for (Device *d : devs) {
            const Tools::DiagInfo &inf = infos[d];
            QStringList issues;
            if (!ready.value(d))
                issues << "mất kết nối điều khiển (đang kết nối lại / lỗi)";
            if (inf.awake == 0)
                issues << "đang TẮT màn hình";
            else if (inf.locked)
                issues << "đang KHÓA màn hình";
            if (issues.isEmpty())
                ++okN;
            else
                problems << "✘ " + names.value(d) + ": " + issues.join(", ");
        }
        QStringList lines{QString("Kiểm tra %1 máy đang tick:").arg(devs.size()), QString("✔ %1 máy sẵn sàng nhận thao tác").arg(okN)};
        lines += problems;
        QMap<QString, QStringList> apps, ratios;
        for (Device *d : devs) {
            const Tools::DiagInfo &inf = infos[d];
            apps[inf.app.isEmpty() ? "?" : inf.app] << names.value(d);
            QRegularExpressionMatch m = QRegularExpression("(\\d+)x(\\d+)").match(inf.size);
            const QString key = m.hasMatch() ? QString::number(m.captured(2).toDouble() / m.captured(1).toDouble(), 'f', 2) : "?";
            ratios[key] << QString("%1 (%2)").arg(names.value(d), inf.size.isEmpty() ? "?" : inf.size);
        }
        auto biggest = [](const QMap<QString, QStringList> &m) {
            QString best;
            for (auto it = m.begin(); it != m.end(); ++it)
                if (best.isEmpty() || it.value().size() > m.value(best).size())
                    best = it.key();
            return best;
        };
        if (apps.size() > 1) {
            const QString main = biggest(apps);
            lines << "" << QString("⚠ Các máy đang mở MÀN HÌNH KHÁC NHAU (đa số: %1, %2 máy):").arg(main).arg(apps[main].size());
            for (auto it = apps.begin(); it != apps.end(); ++it)
                if (it.key() != main)
                    lines << QString("   • %1: %2").arg(it.key(), it.value().mid(0, 6).join(", ")) + (it.value().size() > 6 ? " ..." : "");
        }
        if (ratios.size() > 1) {
            const QString main = biggest(ratios);
            lines << "" << "⚠ Có máy KHÁC TỈ LỆ màn hình — chạm theo tỉ lệ nên có thể lệch nút:";
            for (auto it = ratios.begin(); it != ratios.end(); ++it)
                if (it.key() != main)
                    lines << "   • " + it.value().mid(0, 6).join(", ");
        }
        QMetaObject::invokeMethod(qApp, [self, lines] {
            if (!self)
                return;
            for (const QString &l : lines)
                if (!l.trimmed().isEmpty())
                    self->log(l);
            QMessageBox::information(self, "Kiểm tra máy", lines.join("\n"));
        }, Qt::QueuedConnection);
    }).detach();
}

void MainWindow::wakeDevices()
{
    const QList<Device *> devs = tickedDevices();
    runBatch("Bật màn hình", devs, [](Device *d) { return Tools::wake(d->serial); }, 8);
}

void MainWindow::reconnectBad()
{
    QList<Device *> devs;
    for (Device *d : tickedDevices())
        if (!d->controlReady())
            devs << d;
    if (devs.isEmpty()) {
        log("Không có máy nào bị mất kết nối điều khiển");
        return;
    }
    runBatch("Kết nối lại", devs, [](Device *d) -> Outcome {
        d->restart(d->quality());
        for (int i = 0; i < 30; ++i) {
            std::this_thread::sleep_for(std::chrono::milliseconds(500));
            if (d->controlReady())
                return {true, "đã kết nối lại"};
        }
        return {false, "chưa kết nối lại được (thử rút/cắm lại cáp)"};
    }, 4);
}

void MainWindow::rebootDevices(QList<Device *> devs)
{
    devs.removeAll(nullptr);
    if (devs.isEmpty())
        return;
    QStringList names;
    for (int i = 0; i < std::min<int>(8, devs.size()); ++i)
        names << label(devs[i]);
    if (QMessageBox::question(this, "Khởi động lại", QString("Khởi động lại %1 máy?\n%2%3\n\nMáy mất hình khoảng 1 phút rồi tự hiện lại.")
                                                         .arg(devs.size()).arg(names.join(", "), devs.size() > 8 ? " ..." : ""))
        != QMessageBox::Yes)
        return;
    QHash<QString, QString> nm;
    for (Device *d : devs)
        nm[d->serial] = label(d);
    QPointer<MainWindow> self(this);
    UsbNet *net = m_net;
    runBatch("Khởi động lại", devs, [self, nm, net](Device *d) -> Outcome {
        const QString name = nm.value(d->serial);
        Outcome r = Tools::reboot(d->serial, [self, name](const QString &m) {
            if (self)
                self->logAsync("🔁 " + name + ": " + m);
        });
        if (r.first && net && net->wanted(d->serial)) {
            if (self)
                self->logAsync("🔁 " + name + ": cấp lại Mạng USB...");
            Outcome n = net->connect(d->serial, true, false, [](const QString &) {});
            r.second += " · Mạng USB: " + (n.first ? QString("đã cấp lại") : n.second);
        }
        return r;
    }, 20);
}

// ---------------------------------------------------------------- Mạng USB
void MainWindow::openNetWindow()
{
    if (!m_netWindow) {
        m_netWindow = new NetWindow(this);
        m_netWindow->setAttribute(Qt::WA_DeleteOnClose, false);
    }
    m_netWindow->reload();
    m_netWindow->show();
    m_netWindow->raise();
    m_netWindow->activateWindow();
}

void MainWindow::updateNetBadges()
{
    if (!m_net)
        return;
    for (auto it = m_tiles.begin(); it != m_tiles.end(); ++it) {
        const UsbNet::State st = m_net->deviceState(it.key());
        it.value()->setNet(st.code, st.text);
    }
}

void MainWindow::netStartup()
{
    // mở PhoneWall: trước đó có máy dùng Mạng USB → bật relay; sau đó canh tự cấp lại máy mất mạng
    auto sleepQuit = [this](int ms) {
        for (int i = 0; i < ms / 100 && !m_quit; ++i)
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
    };
    sleepQuit(3000);
    if (!m_quit && !m_net->wantedList().isEmpty()) {
        Outcome r = m_net->ensureRelays();
        if (!r.first)
            logAsync("⚠ Không bật được relay Mạng USB: " + r.second);
    }
    while (!m_quit) {
        sleepQuit(5000);
        if (m_quit || !m_netAuto || m_net->wantedList().isEmpty())
            continue;
        const QStringList online = Adb::listDevicesCached(3000);
        const QSet<QString> on(online.begin(), online.end());
        for (const QString &s : m_net->needReconnect(on)) {
            logAsync(QString("🌐 %1: mất mạng USB → tự cấp lại").arg(Names::get(s).isEmpty() ? s : Names::get(s)));
            UsbNet *net = m_net;
            QPointer<MainWindow> self(this);
            std::thread([net, s, self] {
                Outcome r = net->quickRestore(s);       // thử nhanh: chỉ đặt lại adb reverse
                if (!r.first)
                    r = net->connect(s, true, false, [](const QString &) {});   // không được → cấp lại đầy đủ
                if (self)
                    self->logAsync(QString("🌐 %1: %2 %3").arg(Names::get(s).isEmpty() ? s : Names::get(s), r.first ? "✔" : "✘", r.second));
            }).detach();
        }
    }
}

// ---------------------------------------------------------------- đồng bộ độ phân giải
void MainWindow::syncDisplayDialog()
{
    const QList<Device *> devs = tickedDevices();
    if (devs.isEmpty())
        return;
    Device *ref = (m_active && devs.contains(m_active)) ? m_active : devs.first();
    QApplication::setOverrideCursor(Qt::WaitCursor);
    const Tools::Display cur = Tools::readDisplay(ref->serial);
    QApplication::restoreOverrideCursor();

    QDialog dlg(this);
    dlg.setWindowTitle("Đồng bộ độ phân giải");
    auto *v = new QVBoxLayout(&dlg);
    auto *info = new QLabel(QString("Đặt <b>%1 máy đang tick</b> cùng độ phân giải + mật độ điểm ảnh (dpi)<br>"
                                    "→ giao diện mọi máy giống hệt nhau, chạm đồng bộ không lệch nút.<br>"
                                    "Máy mẫu <b>%2</b> đang là: <b>%3x%4 · %5dpi</b>")
                                .arg(devs.size()).arg(label(ref).toHtmlEscaped()).arg(cur.w).arg(cur.h).arg(cur.dpi));
    v->addWidget(info);
    auto *preset = new QComboBox;
    struct P { QString name; int w, h, dpi; };
    const QList<P> presets = {
        {QString("Giống máy mẫu (%1x%2 · %3dpi)").arg(cur.w).arg(cur.h).arg(cur.dpi), cur.w, cur.h, cur.dpi},
        {"FHD+ 1080x2220 · 420dpi (mặc định S9+ / Note 8)", 1080, 2220, 420},
        {"HD+ 720x1480 · 280dpi (nhẹ máy, hình truyền nhanh)", 720, 1480, 280},
        {"WQHD+ 1440x2960 · 560dpi (nét nhất)", 1440, 2960, 560},
    };
    for (const P &p : presets)
        preset->addItem(p.name);
    v->addWidget(preset);
    auto *row = new QHBoxLayout;
    auto *sw = new QSpinBox, *sh = new QSpinBox, *sd = new QSpinBox;
    sw->setRange(240, 4000);
    sh->setRange(240, 6000);
    sd->setRange(100, 1000);
    row->addWidget(new QLabel("Rộng"));
    row->addWidget(sw);
    row->addWidget(new QLabel("Cao"));
    row->addWidget(sh);
    row->addWidget(new QLabel("dpi"));
    row->addWidget(sd);
    v->addLayout(row);
    auto apply = [&](int i) {
        sw->setValue(presets[i].w);
        sh->setValue(presets[i].h);
        sd->setValue(presets[i].dpi);
    };
    apply(0);
    connect(preset, &QComboBox::currentIndexChanged, &dlg, apply);
    auto *font = new QCheckBox("Đặt cỡ chữ hệ thống = 1.0 (cỡ chữ khác nhau cũng làm lệch nút)");
    font->setChecked(true);
    v->addWidget(font);
    auto *nav = new QCheckBox("Đặt thanh điều hướng = 3 nút (máy dùng cử chỉ vuốt bị lệch phần dưới màn hình)");
    nav->setChecked(true);
    v->addWidget(nav);
    QSettings stAuto("PhoneWall", "PhoneWall");
    const QStringList autoNow = stAuto.value("auto_display").toString().split(',');
    if (autoNow.size() >= 3) {                       // đang có mặc định → hiện sẵn số đó
        sw->setValue(autoNow[0].toInt());
        sh->setValue(autoNow[1].toInt());
        sd->setValue(autoNow[2].toInt());
    }
    auto *autoCb = new QCheckBox("Luôn tự đặt độ phân giải này cho MỌI máy khi mở PhoneWall và khi cắm máy mới");
    autoCb->setChecked(autoNow.size() >= 3);
    autoCb->setStyleSheet("font-weight:bold");
    v->addWidget(autoCb);
    auto *note = new QLabel("ℹ Màn hình S9+ và Note 8 cùng tỉ lệ 18.5:9 nên đặt chung được. "
                            "Vẫn cần xếp icon trang chủ giống nhau và tắt 'Thu phóng màn hình' khác nhau.");
    note->setWordWrap(true);
    note->setStyleSheet("color:#666");
    v->addWidget(note);
    auto *bb = new QDialogButtonBox;
    auto *bApply = bb->addButton("Áp dụng", QDialogButtonBox::AcceptRole);
    auto *bReset = bb->addButton("Trả về mặc định của máy", QDialogButtonBox::ResetRole);
    bb->addButton("Huỷ", QDialogButtonBox::RejectRole);
    int choice = 0;
    connect(bApply, &QPushButton::clicked, &dlg, [&] { choice = 1; dlg.accept(); });
    connect(bReset, &QPushButton::clicked, &dlg, [&] { choice = 2; dlg.accept(); });
    connect(bb, &QDialogButtonBox::rejected, &dlg, &QDialog::reject);
    v->addWidget(bb);
    if (dlg.exec() != QDialog::Accepted || !choice)
        return;

    Tools::Display want;
    want.w = sw->value();
    want.h = sh->value();
    want.dpi = sd->value();
    want.font = 1.0;
    const bool setFont = font->isChecked();
    const bool setNav = nav->isChecked();
    const bool reset = choice == 2;
    if (!reset && autoCb->isChecked()) {
        stAuto.setValue("auto_display", QString("%1,%2,%3,%4,%5").arg(want.w).arg(want.h).arg(want.dpi)
                                            .arg(setFont ? 1 : 0).arg(setNav ? 1 : 0));
        log(QString("📐 Đã lưu mặc định %1x%2 · %3dpi: mở PhoneWall / cắm máy mới sẽ tự đặt").arg(want.w).arg(want.h).arg(want.dpi));
    } else if (stAuto.contains("auto_display")) {
        stAuto.remove("auto_display");
        log("📐 Đã bỏ tự đặt độ phân giải khi mở PhoneWall");
    }
    runBatch(reset ? "Trả độ phân giải mặc định" : QString("Đặt %1x%2 · %3dpi").arg(want.w).arg(want.h).arg(want.dpi), devs,
             [want, setFont, setNav, reset](Device *d) -> Outcome {
                 if (!reset && setNav)
                     Tools::setNavButtons(d->serial);
                 Outcome r = reset ? Tools::resetDisplay(d->serial) : Tools::setDisplay(d->serial, want, setFont);
                 d->restart(d->quality());          // mở lại phiên hình theo kích thước mới
                 return r;
             }, 10);
}

// Máy vừa xuất hiện (mở PhoneWall / cắm mới): đặt độ phân giải mặc định đã lưu, nếu máy đang khác
void MainWindow::applyAutoDisplay(const QString &serial)
{
    const QStringList p = QSettings("PhoneWall", "PhoneWall").value("auto_display").toString().split(',');
    if (p.size() < 5)
        return;
    Tools::Display want;
    want.w = p[0].toInt();
    want.h = p[1].toInt();
    want.dpi = p[2].toInt();
    want.font = 1.0;
    const bool setFont = p[3] == "1", setNav = p[4] == "1";
    if (want.w <= 0 || want.h <= 0 || want.dpi <= 0)
        return;
    QPointer<MainWindow> self(this);
    std::thread([self, serial, want, setFont, setNav] {
        const Tools::Display cur = Tools::readDisplay(serial);
        if (cur.w <= 0 || cur.h <= 0)
            return;                                      // chưa đọc được (máy chưa sẵn sàng) → để yên
        if (std::min(cur.w, cur.h) == std::min(want.w, want.h) && std::max(cur.w, cur.h) == std::max(want.w, want.h)
            && cur.dpi == want.dpi)
            return;                                      // đã đúng → không làm gì, không mở lại hình
        if (setNav)
            Tools::setNavButtons(serial);
        const Outcome r = Tools::setDisplay(serial, want, setFont);
        QMetaObject::invokeMethod(qApp, [self, serial, r, want, cur] {
            if (!self)
                return;
            Device *d = self->m_devices.value(serial);
            self->log(QString("📐 %1: %2x%3 → tự đặt %4x%5 · %6dpi: %7 %8")
                          .arg(d ? self->label(d) : serial).arg(cur.w).arg(cur.h).arg(want.w).arg(want.h).arg(want.dpi)
                          .arg(r.first ? "✔" : "✘", r.second));
            if (d && r.first)
                d->restart(d->quality());                // mở lại phiên hình theo kích thước mới
        }, Qt::QueuedConnection);
    }).detach();
}

// ---------------------------------------------------------------- mở app đồng loạt
void MainWindow::launchAppDialog()
{
    Device *src = m_active;
    if (!src) {
        log("Hãy click chọn 1 máy trước");
        return;
    }
    QApplication::setOverrideCursor(Qt::WaitCursor);
    QStringList apps = Tools::launchableApps(src->serial);
    QApplication::restoreOverrideCursor();
    if (apps.isEmpty()) {
        log("Không đọc được danh sách app của máy");
        return;
    }
    QSettings st("PhoneWall", "PhoneWall");
    const QString last = st.value("last_app").toString();
    QDialog dlg(this);
    dlg.setWindowTitle("Mở app đồng loạt");
    dlg.resize(460, 520);
    auto *v = new QVBoxLayout(&dlg);
    v->addWidget(new QLabel(QString("App trên %1 — gõ để lọc:").arg(label(src))));
    auto *filter = new QLineEdit;
    filter->setPlaceholderText("vd: facebook, tiktok, zalo, chrome...");
    v->addWidget(filter);
    auto *list = new QListWidget;
    list->addItems(apps);
    v->addWidget(list, 1);
    if (const auto f = list->findItems(last, Qt::MatchExactly); !f.isEmpty())
        list->setCurrentItem(f.first());
    connect(filter, &QLineEdit::textChanged, &dlg, [list](const QString &t) {
        for (int i = 0; i < list->count(); ++i)
            list->item(i)->setHidden(!t.isEmpty() && !list->item(i)->text().contains(t, Qt::CaseInsensitive));
    });
    auto *fresh = new QCheckBox("Mở lại từ đầu (tắt app rồi mở) → mọi máy cùng màn hình đầu của app");
    fresh->setChecked(st.value("app_fresh", "true").toString() == "true");
    v->addWidget(fresh);
    auto *closeOthers = new QCheckBox("Đóng hết app khác trước (máy nhẹ, đỡ tốn pin)");
    closeOthers->setChecked(st.value("app_close_others", "false").toString() == "true");
    v->addWidget(closeOthers);
    int nTicked = 0;
    for (Tile *t : m_tiles)
        nTicked += t->check->isChecked();
    auto *allTicked = new QCheckBox(QString("Mở trên TẤT CẢ máy đang tick (%1 máy)").arg(nTicked));
    allTicked->setChecked(nTicked > 1 && st.value("app_all_ticked", "true").toString() == "true");
    allTicked->setEnabled(nTicked > 0);
    allTicked->setToolTip("Bỏ tick: chỉ mở trên máy đang chọn (hoặc các máy Đồng bộ)");
    v->addWidget(allTicked);
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    bb->button(QDialogButtonBox::Ok)->setText("Mở trên các máy");
    connect(bb, &QDialogButtonBox::accepted, &dlg, &QDialog::accept);
    connect(bb, &QDialogButtonBox::rejected, &dlg, &QDialog::reject);
    connect(list, &QListWidget::itemDoubleClicked, &dlg, &QDialog::accept);
    v->addWidget(bb);
    if (dlg.exec() != QDialog::Accepted || !list->currentItem())
        return;
    const QString pkg = list->currentItem()->text();
    const bool fr = fresh->isChecked();
    const bool co = closeOthers->isChecked();
    st.setValue("last_app", pkg);
    st.setValue("app_fresh", fr ? "true" : "false");
    st.setValue("app_close_others", co ? "true" : "false");
    st.setValue("app_all_ticked", allTicked->isChecked() ? "true" : "false");
    QList<Device *> devs;
    if (allTicked->isChecked() && allTicked->isEnabled())
        devs = tickedDevices();
    else
        devs = targets(src);
    if (devs.isEmpty())
        devs = {src};
    const QString keepApps = st.value("keep_apps", Tools::kDefaultKeepApps).toString() + " " + pkg;
    runBatch("Mở " + pkg, devs, [pkg, fr, co, keepApps](Device *d) {
        if (co)
            Tools::closeAllApps(d->serial, keepApps);
        return Tools::launchApp(d->serial, pkg, fr);
    }, 10);
}

// ---------------------------------------------------------------- so sánh màn hình
void MainWindow::compareScreens()
{
    const QList<Device *> devs = tickedDevices();
    if (devs.isEmpty())
        return;
    log(QString("🔎 Đang đọc cài đặt màn hình %1 máy...").arg(devs.size()));
    QHash<Device *, QString> names;
    for (Device *d : devs)
        names[d] = label(d);
    QPointer<MainWindow> self(this);
    std::thread([self, devs, names] {
        QHash<Device *, QList<QPair<QString, QString>>> prof;
        std::mutex mtx;
        int next = 0;
        auto worker = [&] {
            while (true) {
                Device *d;
                {
                    std::lock_guard<std::mutex> l(mtx);
                    if (next >= devs.size())
                        return;
                    d = devs[next++];
                }
                auto p = Tools::screenProfile(d->serial);
                std::lock_guard<std::mutex> l(mtx);
                prof[d] = p;
            }
        };
        std::vector<std::thread> ts;
        for (int i = 0; i < std::min<int>(8, devs.size()); ++i)
            ts.emplace_back(worker);
        for (auto &t : ts)
            t.join();
        QMetaObject::invokeMethod(qApp, [self, devs, names, prof] {
            if (!self)
                return;
            QStringList cols{"Máy"};
            for (const auto &kv : prof.value(devs.first()))
                cols << kv.first;
            auto *dlg = new QDialog(self);
            dlg->setAttribute(Qt::WA_DeleteOnClose);
            dlg->setWindowTitle("So sánh màn hình các máy");
            dlg->resize(1100, 520);
            auto *v = new QVBoxLayout(dlg);
            auto *tip = new QLabel("Ô <b style='color:#d32f2f'>đỏ</b> = khác số đông → nguyên nhân click đồng bộ bị lệch. "
                                   "Độ phân giải / dpi / cỡ chữ / điều hướng: sửa bằng 📐 Đồng bộ độ phân giải. "
                                   "App đang mở / bản app khác: mở cùng app (📲 Mở app), cài cùng 1 file APK.");
            tip->setWordWrap(true);
            v->addWidget(tip);
            auto *t = new QTableWidget(devs.size(), cols.size());
            t->setHorizontalHeaderLabels(cols);
            t->verticalHeader()->setVisible(false);
            t->setEditTriggers(QAbstractItemView::NoEditTriggers);
            t->setSelectionMode(QAbstractItemView::NoSelection);   // tô xanh khi chọn sẽ che mất ô đỏ
            int bad = 0;
            for (int c = 1; c < cols.size(); ++c) {
                QHash<QString, int> count;
                for (Device *d : devs)
                    count[prof.value(d).value(c - 1).second]++;
                QString major;
                for (auto it = count.begin(); it != count.end(); ++it)
                    if (major.isNull() || it.value() > count.value(major))
                        major = it.key();
                for (int r = 0; r < devs.size(); ++r) {
                    const QString val = prof.value(devs[r]).value(c - 1).second;
                    auto *it = new QTableWidgetItem(val.isEmpty() ? QString("?") : val);
                    if (val != major && count.size() > 1) {
                        it->setBackground(QColor("#fde2e2"));
                        it->setForeground(QColor("#d32f2f"));
                        ++bad;
                    }
                    t->setItem(r, c, it);
                }
            }
            for (int r = 0; r < devs.size(); ++r)
                t->setItem(r, 0, new QTableWidgetItem(names.value(devs[r])));
            t->resizeColumnsToContents();
            v->addWidget(t, 1);
            self->log(bad ? QString("🔎 Có %1 ô khác số đông (xem bảng)").arg(bad) : QString("🔎 Các máy giống nhau"));
            dlg->show();
        }, Qt::QueuedConnection);
    }).detach();
}

// ---------------------------------------------------------------- WiFi (adb tcpip)
void MainWindow::removeDevice(const QString &s)
{
    Device *d = m_devices.value(s);
    if (!d || m_removing.contains(s))
        return;
    m_removing.insert(s);
    if (m_focusAux && m_focusAux->serial == s)
        stopFocusAux();
    if (m_gest.active && (m_gest.src == d || m_gest.devs.contains(d)))
        m_gest = Gesture();
    if (m_active == d)
        m_active = nullptr;
    if (m_focus->device() == d)
        m_focus->setDevice(nullptr, {});
    for (const auto &w : m_bigs)
        if (w && w->device == d)
            w->close();
    if (Tile *t = m_tiles.take(s)) {
        m_grid->removeWidget(t);
        t->hide();
        t->deleteLater();
    }
    m_devices.remove(s);
    m_autoSince.remove(s);
    m_dropWarned.remove(s);
    disconnect(d, nullptr, this, nullptr);
    d->setParent(nullptr);
    QPointer<MainWindow> self(this);
    std::thread([d, self, s] {                          // dừng ở luồng phụ → giao diện không đứng
        d->stop();
        QMetaObject::invokeMethod(qApp, [d, self, s] {
            d->deleteLater();                           // sau mọi tín hiệu còn xếp hàng của máy này
            if (self)
                self->m_removing.remove(s);
        }, Qt::QueuedConnection);
    }).detach();
    relayout();
    if (!m_active && !m_tiles.isEmpty()) {
        const QStringList keys = serials();
        setActive(m_devices.value(keys.first()));
    }
}

void MainWindow::wifiEnable()
{
    wifiEnableOn(tickedDevices());
}

void MainWindow::wifiEnableOn(const QList<Device *> &list)
{
    QList<Device *> devs;
    for (Device *d : list)
        if (d && !Wifi::isWifiSerial(d->serial))
            devs << d;
    if (devs.isEmpty()) {
        log("📶 Không có máy cắm USB nào để chuyển (máy có 📶 là đang chạy WiFi rồi)");
        return;
    }
    QPointer<MainWindow> self(this);
    runBatch("📶 Chuyển sang WiFi", devs, [self](Device *d) {
        const QString serial = d->serial;
        return Wifi::enable(serial, [self, serial](const QString &t) {
            if (self)
                self->logAsync("📶 " + (Names::get(serial).isEmpty() ? serial : Names::get(serial)) + ": " + t);
        });
    }, 4, [this](Device *, Outcome r) {
        if (r.first)
            QTimer::singleShot(800, this, &MainWindow::refresh);
    });
}

void MainWindow::wifiAddByIp()
{
    bool ok = false;
    const QString text = QInputDialog::getMultiLineText(this, "Thêm máy WiFi",
        "IP của điện thoại (mỗi dòng 1 máy, vd 192.168.1.23).\n"
        "Máy phải đã bật adb WiFi trước đó (cắm USB + 'Chuyển sang WiFi' 1 lần) và chưa khởi động lại.",
        QString(), &ok);
    if (!ok)
        return;
    QStringList addrs;
    for (const QString &line : text.split(QRegularExpression("[\\s,;]+"), Qt::SkipEmptyParts))
        addrs << line;
    if (addrs.isEmpty())
        return;
    QPointer<MainWindow> self(this);
    std::thread([self, addrs] {
        for (const QString &a : addrs) {
            const Outcome r = Wifi::connectAddr(a, [](const QString &) {});
            if (self)
                self->logAsync(QString("📶 %1: %2 %3").arg(a, r.first ? "✔" : "✘", r.second));
        }
        QMetaObject::invokeMethod(qApp, [self] { if (self) self->refresh(); }, Qt::QueuedConnection);
    }).detach();
}

void MainWindow::wifiDisable()
{
    wifiDisableOn(tickedDevices());
}

void MainWindow::wifiDisableOn(const QList<Device *> &list)
{
    QList<Device *> devs;
    for (Device *d : list)
        if (d && (Wifi::isWifiSerial(d->serial) || !Wifi::addrOfUsb(d->serial).isEmpty()))
            devs << d;
    if (devs.isEmpty()) {
        log("📶 Không có máy nào đang chạy WiFi trong số máy đã chọn");
        return;
    }
    if (QMessageBox::question(this, "Tắt WiFi", QString("Tắt chế độ WiFi trên %1 máy?\n"
            "Máy chưa cắm cáp sẽ mất kết nối tới khi cắm USB lại.").arg(devs.size())) != QMessageBox::Yes)
        return;
    runBatch("🔌 Về lại cắm cáp", devs, [](Device *d) { return Wifi::disable(d->serial); }, 4,
             [this](Device *, Outcome) { QTimer::singleShot(1500, this, &MainWindow::refresh); });
}

void MainWindow::wifiLoop()
{
    // máy WiFi rớt → tự nối lại; máy vừa khởi động lại mà cắm USB → tự bật lại WiFi
    auto sleepQuit = [this](int ms) {
        for (int i = 0; i < ms / 100 && !m_quit; ++i)
            std::this_thread::sleep_for(std::chrono::milliseconds(100));
    };
    QHash<QString, qint64> lastTry;
    QHash<QString, QString> lastMsg;
    auto inflight = std::make_shared<std::atomic<int>>(0);
    QString lastSig;
    sleepQuit(4000);
    while (!m_quit) {
        const QList<Wifi::Entry> list = Wifi::saved();
        if (list.isEmpty()) {
            sleepQuit(5000);
            continue;
        }
        const QStringList online = Adb::listDevicesCached(3000);
        const qint64 now = QDateTime::currentMSecsSinceEpoch();
        QStringList on;
        for (const Wifi::Entry &e : list) {
            if (online.contains(e.addr)) {
                on << e.addr;
                lastMsg.remove(e.addr);
                continue;
            }
            const bool usbHere = !e.usb.isEmpty() && online.contains(e.usb);
            if (now - lastTry.value(e.addr) < (usbHere ? 45000 : 10000) || *inflight >= 8)
                continue;
            lastTry[e.addr] = now;
            const QString who = Names::get(e.usb.isEmpty() ? e.addr : e.usb);
            const QString name = who.isEmpty() ? e.addr : who;
            QPointer<MainWindow> self(this);
            ++*inflight;
            if (usbHere) {                              // vừa khởi động lại, đang cắm cáp → bật lại WiFi
                const QString usb = e.usb;
                std::thread([self, usb, name, inflight] {
                    const Outcome r = Wifi::enable(usb, [](const QString &) {});
                    if (self)
                        self->logAsync(QString("📶 %1: cắm USB → tự bật lại WiFi %2 %3").arg(name, r.first ? "✔" : "✘", r.second));
                    --*inflight;
                }).detach();
            } else {
                const QString addr = e.addr;
                const bool first = !lastMsg.contains(addr);
                lastMsg[addr] = "x";
                std::thread([self, addr, name, inflight, first] {
                    const bool ok = Wifi::reconnect(addr);
                    if (self && (ok || first))
                        self->logAsync(ok ? QString("📶 %1: đã nối lại WiFi").arg(name)
                                          : QString("📶 %1: mất WiFi (%2) → đang thử nối lại. Máy khởi động lại thì cắm USB 1 lần").arg(name, addr));
                    --*inflight;
                }).detach();
            }
        }
        on.sort();
        const QString sig = on.join(',');
        if (sig != lastSig) {                           // máy WiFi lên / xuống → quét lại để đổi ô
            lastSig = sig;
            QPointer<MainWindow> self(this);
            QMetaObject::invokeMethod(qApp, [self] { if (self) self->refresh(); }, Qt::QueuedConnection);
        }
        sleepQuit(5000);
    }
}

// ---------------------------------------------------------------- tiết kiệm pin
void MainWindow::setScreensOff(const QList<Device *> &devs, bool off)
{
    if (devs.isEmpty())
        return;
    for (Device *d : devs)
        d->setScreenOff(off);
    log(QString(off ? "🌙 Tắt màn hình %1 máy (vẫn xem trên PC; bấm nút nguồn trên máy hoặc ☀ để bật lại)"
                    : "☀ Bật lại màn hình %1 máy").arg(devs.size()));
}

// ---------------------------------------------------------------- đóng hết app
void MainWindow::closeAllDialog()
{
    const QList<Device *> devs = tickedDevices();
    if (devs.isEmpty())
        return;
    QSettings st("PhoneWall", "PhoneWall");
    QDialog dlg(this);
    dlg.setWindowTitle("Đóng hết app");
    auto *v = new QVBoxLayout(&dlg);
    v->addWidget(new QLabel(QString("Đóng tất cả app đang chạy trên <b>%1 máy</b> đang tick, về màn hình chính.<br>"
                                    "Luôn giữ: màn hình chính, bàn phím, thanh hệ thống, Mạng USB.").arg(devs.size())));
    v->addWidget(new QLabel("Không đóng thêm các app này (tên gói, cách nhau dấu cách) — app proxy/VPN nên để ở đây:"));
    auto *keep = new QLineEdit(st.value("keep_apps", Tools::kDefaultKeepApps).toString());
    v->addWidget(keep);
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    bb->button(QDialogButtonBox::Ok)->setText("🧹 Đóng hết");
    connect(bb, &QDialogButtonBox::accepted, &dlg, &QDialog::accept);
    connect(bb, &QDialogButtonBox::rejected, &dlg, &QDialog::reject);
    v->addWidget(bb);
    dlg.resize(520, 160);
    if (dlg.exec() != QDialog::Accepted)
        return;
    const QString keepApps = keep->text().trimmed();
    st.setValue("keep_apps", keepApps);
    runBatch("🧹 Đóng hết app", devs, [keepApps](Device *d) { return Tools::closeAllApps(d->serial, keepApps); }, 10);
}

// ---------------------------------------------------------------- số thứ tự dùng chung với toolclick
void MainWindow::writeOrderFile(const QStringList &keys)
{
    // toolclick đọc file này để đánh số máy y như ô #số trên PhoneWall
    QJsonObject order;
    for (int i = 0; i < keys.size(); ++i) {
        order[keys[i]] = i + 1;
        const QString usb = Wifi::usbOf(keys[i]);          // máy WiFi: serial cáp USB cũng mang cùng số
        if (!usb.isEmpty() && !order.contains(usb))
            order[usb] = i + 1;
    }
    const QByteArray sig = QJsonDocument(order).toJson(QJsonDocument::Compact);
    if (sig == m_lastOrder)
        return;
    m_lastOrder = sig;
    QJsonObject root{{"order", order}, {"updated", double(QDateTime::currentMSecsSinceEpoch()) / 1000.0}};
    QSaveFile f(QFileInfo(Names::file()).absolutePath() + "/device_order.json");
    if (f.open(QIODevice::WriteOnly)) {
        f.write(QJsonDocument(root).toJson(QJsonDocument::Indented));
        f.commit();
    }
}

// ---------------------------------------------------------------- kích thước hình từng máy (cho Coord / toolclick so)
void MainWindow::writeDisplayInfo()
{
    QJsonObject devs;
    for (auto it = m_devices.constBegin(); it != m_devices.constEnd(); ++it) {
        Device *d = it.value();
        if (!d || d->aux)
            continue;
        const int vw = d->vidW, vh = d->vidH, fw = d->frameW, fh = d->frameH;
        if (vw <= 0 && fw <= 0)
            continue;
        QJsonObject o{{"video", QJsonArray{vw, vh}}, {"frame", QJsonArray{fw, fh}}};
        devs[it.key()] = o;
        const QString usb = Wifi::usbOf(it.key());
        if (!usb.isEmpty() && !devs.contains(usb))
            devs[usb] = o;
    }
    const QByteArray sig = QJsonDocument(devs).toJson(QJsonDocument::Compact)
                           + QSettings("PhoneWall", "PhoneWall").value("auto_display").toString().toUtf8();
    const qint64 now = QDateTime::currentMSecsSinceEpoch();
    if (sig == m_lastDisp && now - m_lastDispMs < 30000)
        return;                                         // không đổi: 30 giây mới ghi lại 1 lần (để biết PhoneWall còn chạy)
    m_lastDisp = sig;
    m_lastDispMs = now;
    QJsonObject root{{"devices", devs},
                     {"auto_display", QSettings("PhoneWall", "PhoneWall").value("auto_display").toString()},
                     {"updated", double(now) / 1000.0}};
    QSaveFile f(QFileInfo(Names::file()).absolutePath() + "/phonewall_display.json");
    if (f.open(QIODevice::WriteOnly)) {
        f.write(QJsonDocument(root).toJson(QJsonDocument::Indented));
        f.commit();
    }
}

void MainWindow::phoneWifi(const QList<Device *> &devs, bool on)
{
    if (devs.isEmpty())
        return;
    if (!on) {
        int wifiN = 0;
        for (Device *d : devs)
            wifiN += Wifi::isWifiSerial(d->serial);
        if (wifiN && QMessageBox::question(this, "Tắt WiFi điện thoại",
                QString("%1 máy đang xem QUA WiFi — tắt WiFi là mất kết nối tới máy đó (phải cắm cáp lại).\nVẫn tắt?")
                    .arg(wifiN)) != QMessageBox::Yes)
            return;
    }
    runBatch(on ? "📡 Bật WiFi điện thoại" : "📡 Tắt WiFi điện thoại", devs,
             [on](Device *d) { return Tools::setPhoneWifi(d->serial, on); }, 6);
}

// ---------------------------------------------------------------- xuất tài khoản (Gmail ...) từng máy
void MainWindow::exportAccounts()
{
    const QList<Device *> devs = tickedDevices();
    if (devs.isEmpty())
        return;
    struct Row { QString model, google, other; };
    auto rows = std::make_shared<QHash<QString, Row>>();
    auto mtx = std::make_shared<std::mutex>();
    QStringList order = m_tiles.keys();
    order.sort();                                         // đúng số #n trên ô máy
    runBatch("📧 Đọc tài khoản", devs, [rows, mtx](Device *d) -> Outcome {
        // lấy NGUYÊN dòng có "Account {" rồi tự tách name / type (mỗi bản Android ghi hơi khác nhau,
        // vd thêm trường sau type → khuôn cứng cũ đọc sai, máy có Gmail mà bảng trống)
        const QString out = Adb::shell(d->serial,
            "echo \"MODEL=$(getprop ro.product.model)\"; dumpsys account | grep 'Account {'", 40000);
        Row r;
        QStringList google, other;
        static const QRegularExpression acc("Account \\{\\s*name=([^,}]+)[^}]*?type=([^,}\\s]+)");
        auto it = acc.globalMatch(out);
        QSet<QString> seen;                               // dumpsys liệt kê 1 tài khoản nhiều lần (theo từng user / mục)
        while (it.hasNext()) {
            const auto m = it.next();
            const QString name = m.captured(1).trimmed(), type = m.captured(2).trimmed();
            if (seen.contains(type + "|" + name))
                continue;
            seen.insert(type + "|" + name);
            if (type == "com.google")                     // ĐÚNG loại Gmail (Duo / Meet cũng là com.google.xxx)
                google << name;
            else
                other << QString("%1: %2").arg(type.section('.', -1), name);   // vd katana: 1000..., osp: ...
        }
        const QRegularExpressionMatch mm = QRegularExpression("MODEL=([^\\r\\n]*)").match(out);
        r.model = mm.hasMatch() ? mm.captured(1).trimmed() : QString();
        QString out2;
        if (google.isEmpty()) {
            // Nguồn 2: danh sách tài khoản ĐỒNG BỘ (dumpsys content). Có máy (vd SM-G960U) "dumpsys account"
            // không trả về dòng nào dù máy có Gmail.
            out2 = Adb::shell(d->serial, "dumpsys content | grep -i 'com.google' | head -n 200", 40000);
            static const QRegularExpression email("[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\\.[A-Za-z]{2,}");
            for (const QString &line : out2.split('\n')) {
                if (!line.contains("com.google", Qt::CaseInsensitive))
                    continue;
                auto em = email.globalMatch(line);
                while (em.hasNext()) {
                    const QString e = em.next().captured(0);
                    if (!google.contains(e, Qt::CaseInsensitive))
                        google << e;
                }
            }
        }
        r.google = google.join("; ");
        r.other = other.join("; ");
        if (google.isEmpty()) {                           // vẫn không thấy Gmail → lưu dữ liệu thô của CẢ 2 nguồn
            QDir().mkpath(QCoreApplication::applicationDirPath() + "/logs");
            QFile f(QCoreApplication::applicationDirPath() + QString("/logs/taikhoan_%1.txt").arg(QString(d->serial).replace(':', '_')));
            // + 80 dòng đầu "dumpsys account" NGUYÊN BẢN (không lọc) → thấy máy ghi tài khoản kiểu gì
            const QString raw = Adb::shell(d->serial, "dumpsys account 2>&1 | head -n 80", 40000);
            if (f.open(QIODevice::WriteOnly))
                f.write((out + "\n----- dumpsys content (com.google) -----\n" + out2
                         + "\n----- dumpsys account (nguyên bản, 80 dòng đầu) -----\n" + raw).toUtf8());
        }
        {
            std::lock_guard<std::mutex> l(*mtx);
            (*rows)[d->serial] = r;
        }
        return {true, google.isEmpty() ? QString("không có Gmail") : QString("%1 Gmail").arg(google.size())};
    }, 8, {}, 0, [this, rows, order, devs](int, int, const QString &) {
        QList<QStringList> table;
        for (Device *d : devs) {
            if (!m_devices.values().contains(d))
                continue;
            const Row r = rows->value(d->serial);
            table << QStringList{QString::number(order.indexOf(d->serial) + 1), Names::get(d->serial), d->serial,
                                 r.model, r.google, r.other};
        }
        std::sort(table.begin(), table.end(), [](const QStringList &a, const QStringList &b) { return a[0].toInt() < b[0].toInt(); });
        const QStringList head{"Số", "Tên máy", "Serial", "Dòng máy", "Gmail", "Tài khoản khác"};

        auto *dlg = new QDialog(this);
        dlg->setAttribute(Qt::WA_DeleteOnClose);
        dlg->setWindowTitle(QString("📧 Tài khoản trên %1 máy").arg(table.size()));
        dlg->resize(1000, 560);
        auto *v = new QVBoxLayout(dlg);
        auto *tw = new QTableWidget(table.size(), head.size());
        tw->setHorizontalHeaderLabels(head);
        for (int i = 0; i < table.size(); ++i)
            for (int j = 0; j < head.size(); ++j) {
                auto *it = new QTableWidgetItem(table[i][j]);
                if (j == 4 && table[i][j].isEmpty())
                    it->setBackground(QColor("#ffd6d6"));   // máy chưa đăng nhập Gmail
                tw->setItem(i, j, it);
            }
        tw->resizeColumnsToContents();
        tw->horizontalHeader()->setStretchLastSection(true);
        tw->setEditTriggers(QAbstractItemView::NoEditTriggers);
        v->addWidget(tw);
        auto toText = [table, head](QChar sep) {
            auto cell = [sep](QString c) {
                if (sep == ',' && (c.contains(',') || c.contains('"') || c.contains(';'))) {
                    c.replace("\"", "\"\"");
                    c = "\"" + c + "\"";
                }
                return c;
            };
            QStringList lines;
            QStringList h;
            for (const QString &c : head)
                h << cell(c);
            lines << h.join(sep);
            for (const QStringList &r : table) {
                QStringList l;
                for (const QString &c : r)
                    l << cell(c);
                lines << l.join(sep);
            }
            return lines.join("\r\n");
        };
        auto *bar = new QHBoxLayout;
        auto *save = new QPushButton("💾 Lưu file Excel (.csv)");
        auto *copy = new QPushButton("📋 Copy bảng (dán vào Excel / Google Sheets)");
        auto *close = new QPushButton("Đóng");
        bar->addWidget(save);
        bar->addWidget(copy);
        bar->addStretch(1);
        bar->addWidget(close);
        v->addLayout(bar);
        connect(close, &QPushButton::clicked, dlg, &QDialog::close);
        connect(copy, &QPushButton::clicked, dlg, [this, toText] {
            QApplication::clipboard()->setText(toText('\t'));
            log("📧 Đã copy bảng tài khoản — dán (Ctrl+V) vào Excel / Google Sheets");
        });
        connect(save, &QPushButton::clicked, dlg, [this, dlg, toText] {
            const QString path = QFileDialog::getSaveFileName(dlg, "Lưu danh sách tài khoản",
                QDir::homePath() + "/Desktop/tai_khoan_" + QDateTime::currentDateTime().toString("yyyyMMdd_HHmm") + ".csv",
                "CSV (Excel) (*.csv)");
            if (path.isEmpty())
                return;
            QFile f(path);
            if (!f.open(QIODevice::WriteOnly)) {
                QMessageBox::warning(dlg, "Lỗi", "Không ghi được file: " + path);
                return;
            }
            f.write("\xEF\xBB\xBF");                       // BOM: Excel đọc đúng tiếng Việt
            f.write(toText(',').toUtf8());
            f.close();
            log("📧 Đã lưu " + path);
        });
        dlg->show();
    });
}

// ---------------------------------------------------------------- luồng phụ cho khung lớn
void MainWindow::setFocusAux(Device *d)
{
    stopFocusAux();
    if (!d || !m_focus->view() || m_quality->currentText() != kAuto)
        return;                                         // độ nét cố định (giống Xiaowei): KHÔNG đổi luồng khi chọn máy
    // Luồng phụ (2 phiên hình cùng lúc) KHÔNG chạy được trên S9 / SC-02K / SCV38 (log: "[khung lớn] mất kết nối")
    // → TẮT hẳn. Chọn máy = nâng nét luồng chính NGAY (mất ~1-2 giây mở lại, không mờ kéo dài).
    if (true) {
        ScreenView *v = m_focus->view();
        const int ls = std::max({v->width(), v->height(), m_focus->width(), m_focus->height() - 90});
        const Quality want = forSerial(d->serial, autoTier(ls, int(m_devices.size())));
        if (want != d->quality())
            d->restart(want);
        return;
    }
    ScreenView *fv = m_focus->view();
    // khung vừa tạo chưa giãn hết cỡ (mới ~160x280) → lấy cỡ cả khung lớn, nếu không sẽ mở luồng 320p → mờ
    const int fw = std::max(fv->width(), m_focus->width() - 10), fh = std::max(fv->height(), m_focus->height() - 90);
    const int longSide = std::max(fw, fh);
    const Quality q = forSerial(d->serial, focusQuality(longSide > 50 ? longSide : 800));
    auto *aux = new Device(d->serial, m_nextPort++, q, nullptr);
    aux->aux = true;
    aux->dispW = int(fw * fv->devicePixelRatioF());
    aux->dispH = int(fh * fv->devicePixelRatioF());
    m_focusAux = aux;
    m_focusAuxSince = nowMs();
    fv->setAuxSource(aux);                              // tới khi có hình nét: vẫn hiện hình từ luồng chính
    // luồng phụ rớt khi CHƯA có hình nét → bỏ luồng phụ, nâng nét luồng chính NGAY (cách cũ) + ghi lý do từ log server
    QPointer<Device> g0(aux);
    connect(aux, &Device::logLine, this, [this, d, g0](const QString &t) {
        if (!g0 || m_focusAux != g0.data())
            return;
        if (m_focus->view() && m_focus->view()->auxLive()) {
            log(label(d) + " [khung lớn]: " + t);
            return;
        }
        QString why;
        QFile f(QCoreApplication::applicationDirPath() + QString("/logs/scrcpy_%1_khunglon.log")
                                                            .arg(QString(d->serial).replace(':', '_')));
        if (f.open(QIODevice::ReadOnly)) {
            QStringList lines = QString::fromUtf8(f.readAll()).split('\n', Qt::SkipEmptyParts);
            QStringList keep;
            for (int i = lines.size() - 1; i >= 0 && keep.size() < 3; --i)
                if (lines[i].contains("ERROR") || lines[i].contains("Exception") || lines[i].contains("WARN"))
                    keep.prepend(lines[i].trimmed().left(160));
            why = keep.join(" | ");
        }
        log(label(d) + " [khung lớn] không mở được luồng nét (" + t + ")" + (why.isEmpty() ? QString() : " — server: " + why)
            + " → nâng nét luồng chính");
        m_auxOffUntil = nowMs() + 5 * 60 * 1000;          // máy này không mở được 2 phiên → 5 phút dùng cách cũ
        stopFocusAux();
        if (m_devices.values().contains(d) && m_focus->view()) {
            const int ls = std::max(m_focus->view()->width(), m_focus->view()->height());
            d->restart(forSerial(d->serial, autoTier(ls, int(m_devices.size()))));
        }
    });
    aux->start();
    // báo 1 lần khi khung lớn đã nét (để biết luồng phụ chạy)
    QPointer<Device> guard(aux);
    auto once = std::make_shared<bool>(false);
    connect(aux, &Device::frame, this, [this, d, once, guard](const QImage &img) {
        if (*once || !guard)
            return;
        *once = true;
        log(QString("%1: khung lớn nét %2x%3 ✔").arg(label(d)).arg(img.width()).arg(img.height()));
    });
    // 12 giây chưa có hình nét → nâng nét luồng chính NGAY cho máy này (cách cũ), lần chọn sau lại thử luồng phụ
    QTimer::singleShot(12000, this, [this, guard, d] {
        if (!guard || m_focusAux != guard.data() || !m_focus->view() || m_focus->view()->auxLive())
            return;
        log(label(d) + ": luồng nét khung lớn không lên (" + guard->phase() + ") → nâng nét luồng chính");
        stopFocusAux();
        if (m_devices.values().contains(d) && m_focus->view()) {
            const int ls = std::max(m_focus->view()->width(), m_focus->view()->height());
            d->restart(forSerial(d->serial, autoTier(ls, int(m_devices.size()))));   // đúng mức tự động sẽ chọn
        }
    });
}

void MainWindow::stopFocusAux()
{
    Device *a = m_focusAux;
    if (!a)
        return;
    m_focusAux = nullptr;
    disconnect(a, nullptr, nullptr, nullptr);
    std::thread([a] {                                   // dừng ở luồng phụ → bấm đổi máy không bị khựng
        a->stop();
        QMetaObject::invokeMethod(qApp, [a] { a->deleteLater(); }, Qt::QueuedConnection);
    }).detach();
}
