#include "Dialogs.h"
#include "MainWindow.h"
#include "UsbNet.h"

#include <QComboBox>
#include <QDialogButtonBox>
#include <QFile>
#include <QFileDialog>
#include <QFileInfo>
#include <QHBoxLayout>
#include <QHeaderView>
#include <QMenu>
#include <QMessageBox>
#include <QPlainTextEdit>
#include <QPointer>
#include <QPushButton>
#include <QSettings>
#include <QTimer>
#include <QVBoxLayout>

#include <QApplication>

#include <algorithm>
#include <atomic>
#include <tuple>
#include <memory>
#include <thread>

namespace {
QPushButton *colorButton(const QString &text, const QString &color)
{
    auto *b = new QPushButton(text);
    b->setStyleSheet(QString("QPushButton{background:%1; padding:5px 10px; border:1px solid #bbb; border-radius:4px}").arg(color));
    return b;
}

const char *kNetHelp = R"(<h3>🌐 Mạng USB — cấp mạng cho điện thoại qua cáp USB</h3>
<p>Máy <b>không cần SIM / WiFi</b>. PC chia mạng cho từng máy qua cáp USB. Mỗi máy dùng được <b>1 proxy riêng</b>
(proxy gắn ở PC, máy không cần app proxy).</p>
<p><b>Cần cạnh PhoneWall.exe:</b> <code>usbnet_relay.py</code> (đi kèm bản Python) và <b>Python</b> đã cài trên PC
(relay chạy bằng Python, thành tiến trình riêng). App <b>gnirehtet.apk</b> được tự tải lần đầu.</p>
<p style="background:#fde2e2;padding:4px">⚠ <b>Relay chạy trên PC là đường mạng của máy.</b> Tắt relay / tắt PC / rút cáp = máy MẤT MẠNG.
Tắt PhoneWall thì máy <b>vẫn có mạng</b>; muốn ngắt hẳn bấm <b>Tắt relay</b>.</p>
<p style="background:#fde2e2;padding:4px">⛔ <b>Không dùng chung với app VPN / proxy khác trên máy</b> (SocksDroid, v2rayNG...).
Android chỉ cho 1 VPN chạy.</p>
<b>Các bước</b><ol>
<li>Chọn máy (không chọn = tất cả) → <b>Cấp mạng (máy chọn)</b>. Lần đầu tool tự cài app + tự bấm OK hộp thoại VPN.</li>
<li>Cột <b>Mạng = Đã cấp</b>, cột <b>Kiểm tra = có mạng</b> là xong.</li></ol>
<b>Proxy (mỗi máy 1 IP)</b><ol>
<li><b>Nhập proxy</b> → mỗi dòng 1 proxy: <code>ip:port</code>, <code>ip:port:user:pass</code>, <code>user:pass@ip:port</code>,
<code>user:pass:ip:port</code>, ghi loại đầu dòng nếu biết: <code>http://</code> <code>socks5://</code> <code>socks4://</code>.
Mỗi máy 1 proxy: proxy trùng tự bỏ qua, không quay vòng.
Dán lại cả danh sách cũng được: proxy đã cấp cho máy tự bỏ, proxy còn lại cấp cho máy lỗi (chưa có proxy / proxy die / trùng),
rồi tự Cấp mạng cho máy đó. Proxy dư được lưu, lần sau mở Nhập proxy là có sẵn. Proxy của máy được lưu thêm ở <code>usbnet_proxies_pw.json</code>.
Ô Proxy tô đỏ = 2 máy dùng chung 1 proxy → bấm <b>Bỏ proxy trùng</b>. Sửa 1 máy: bấm đúp ô Proxy.</li>
<li>Đổi proxy khi máy đang có mạng: áp dụng ngay, không cần cấp lại.</li>
<li><b>Check proxy</b> → xem IP + tốc độ, tự nhận HTTP / SOCKS5 / SOCKS4. <b>Xoá proxy die</b> để bỏ proxy chết.
"proxy không trả lời" = proxy chết, hết hạn hoặc chưa whitelist IP của PC.</li></ol>
<b>Cấp trực tiếp (không qua cáp)</b><ol>
<li><b>Cấp trực tiếp → SocksDroid (máy chọn)</b>: điền proxy của dòng đó vào app SocksDroid trên máy.
Máy đi mạng bằng WiFi/4G của chính nó. <b>Chỉ proxy SOCKS5</b>. Không bật ON — kiểm tra rồi bật tay.</li>
<li>Máy đang dùng Mạng USB thì <b>Ngắt mạng</b> trước khi bật SocksDroid (Android chỉ cho 1 VPN).</li></ol>)";
// 2 dòng cùng IP:port + cùng user = cùng 1 proxy (không phân biệt http/socks)
QString proxyKey(const QString &raw)
{
    auto p = Tools::parseProxy(raw);
    return p ? QString("%1:%2:%3").arg(p->host.toLower()).arg(p->port).arg(p->user) : QString();
}
} // namespace

// =====================================================================================
// NetWindow
// =====================================================================================
NetWindow::NetWindow(MainWindow *w) : m_wall(w), m_net(w->usbNet())
{
    setWindowTitle("🌐 Mạng USB — cấp mạng cho điện thoại qua cáp USB");
    resize(1320, 680);
    QSettings st("PhoneWall", "PhoneWall");
    auto *lay = new QVBoxLayout(this);

    auto *r1 = new QHBoxLayout, *r1b = new QHBoxLayout;
    m_relayLbl = new QLabel("Relay: ?");
    m_relayLbl->setStyleSheet("font-weight:bold");
    r1->addWidget(m_relayLbl);
    struct B { const char *t; std::function<void()> fn; const char *c; };
    const QList<B> buttons = {
        {"Bật relay", [this] {
             std::thread([this] {
                 Outcome r = m_net->ensureRelays();
                 m_wall->logAsync(r.first ? QString("🌐 Relay đã bật") : "⚠ Relay lỗi: " + r.second);
             }).detach();
         }, "#d4edda"},
        {"Tắt relay", [this] {
             if (QMessageBox::question(this, "Tắt relay", "Tắt relay = TẤT CẢ máy đang dùng Mạng USB sẽ MẤT MẠNG. Tắt?") == QMessageBox::Yes)
                 std::thread([this] { m_net->stopRelays(); }).detach();
         }, "#f8d7da"},
        {"Cấp mạng (máy chọn)", [this] { connectSel(); }, "#d4edda"},
        {"Ngắt mạng (máy chọn)", [this] { disconnectSel(); }, "#f8d7da"},
        {"Nhập proxy", [this] { importProxy(); }, "#fff3cd"},
        {"Check proxy", [this] { checkSel(); }, "#e8f0fe"},
        {"Xoá proxy die", [this] { removeDead(); }, "#f8d7da"},
        {"Bỏ proxy trùng", [this] { removeDuplicates(); }, "#f8d7da"},
        {"Xoá proxy (máy chọn)", [this] { clearProxySel(); }, "#eeeeee"},
        {"Cấp trực tiếp → SocksDroid (máy chọn)", [this] { directSel(); }, "#e1f5fe"},
        {"Kiểm tra mạng (máy chọn)", [this] { testSel(); }, "#e8f0fe"},
        {"Khởi động lại (máy chọn)", [this] {
             QList<Device *> devs;
             for (const QString &s : selected())
                 if (Device *d = m_wall->device(s))
                     devs << d;
             m_wall->rebootDevices(devs);
         }, "#ffe0b2"},
        {"Hướng dẫn", [this] { showHelp(); }, "#d6e4ff"},
    };
    for (const B &b : buttons) {
        auto *btn = colorButton(QString::fromUtf8(b.t), b.c);
        connect(btn, &QPushButton::clicked, this, b.fn);
        (r1->count() < 8 ? r1 : r1b)->addWidget(btn);
    }
    r1->addStretch(1);
    r1b->addStretch(1);
    lay->addLayout(r1);
    lay->addLayout(r1b);

    auto *r2 = new QHBoxLayout;
    r2->addWidget(new QLabel("Số máy cùng lúc:"));
    m_parallel = new QSpinBox;
    m_parallel->setRange(0, 100);
    m_parallel->setSpecialValueText("Tất cả");
    m_parallel->setValue(st.value("net_parallel", 5).toInt());
    r2->addWidget(m_parallel);
    r2->addWidget(new QLabel(" Delay luồng (giây):"));
    m_delay = new QDoubleSpinBox;
    m_delay->setRange(0, 30);
    m_delay->setSingleStep(0.5);
    m_delay->setValue(st.value("net_delay", 1.0).toDouble());
    r2->addWidget(m_delay);
    r2->addWidget(new QLabel(" Máy/relay:"));
    m_perRelay = new QSpinBox;
    m_perRelay->setRange(1, 200);
    m_perRelay->setValue(m_net->perRelay());
    m_perRelay->setToolTip("Mỗi relay (1 tiến trình) gánh bao nhiêu máy. 100 máy, 25 máy/relay → 4 relay song song.");
    r2->addWidget(m_perRelay);
    m_autoVpn = new QCheckBox("Tự đồng ý VPN");
    m_autoVpn->setChecked(st.value("net_auto_vpn", "true").toString() == "true");
    m_autoRe = new QCheckBox("Tự cấp lại khi mất mạng");
    m_autoRe->setChecked(m_wall->netAuto());
    m_testAfter = new QCheckBox("Kiểm tra mạng sau khi cấp");
    m_testAfter->setChecked(st.value("net_test_after", "true").toString() == "true");
    for (QCheckBox *c : {m_autoVpn, m_autoRe, m_testAfter}) {
        r2->addWidget(c);
        connect(c, &QCheckBox::toggled, this, [this] { saveOpts(); });
    }
    connect(m_parallel, &QSpinBox::valueChanged, this, [this] { saveOpts(); });
    connect(m_delay, &QDoubleSpinBox::valueChanged, this, [this] { saveOpts(); });
    connect(m_perRelay, &QSpinBox::valueChanged, this, [this] { saveOpts(); });
    r2->addStretch(1);
    m_countLbl = new QLabel;
    r2->addWidget(m_countLbl);
    auto *bt = new QPushButton("Chọn = máy đang tick");
    connect(bt, &QPushButton::clicked, this, [this] { selectTicked(); });
    r2->addWidget(bt);
    auto *br = new QPushButton("Tải lại");
    connect(br, &QPushButton::clicked, this, [this] { reload(); });
    r2->addWidget(br);
    lay->addLayout(r2);

    m_table = new QTableWidget(0, C_COUNT);
    m_table->setHorizontalHeaderLabels({"STT", "Tên máy", "Serial", "Model", "Mạng", "Kiểm tra / tiến trình", "Proxy",
                                        "IP proxy (check)", "Lưu lượng", "Thao tác"});
    m_table->verticalHeader()->setVisible(false);
    m_table->setSelectionBehavior(QAbstractItemView::SelectRows);
    m_table->setSelectionMode(QAbstractItemView::ExtendedSelection);
    m_table->setEditTriggers(QAbstractItemView::DoubleClicked);
    m_table->setContextMenuPolicy(Qt::CustomContextMenu);
    connect(m_table, &QTableWidget::customContextMenuRequested, this, &NetWindow::ctxMenu);
    connect(m_table, &QTableWidget::itemChanged, this, &NetWindow::itemChanged);
    connect(m_table, &QTableWidget::itemSelectionChanged, this, &NetWindow::updateCount);
    m_table->horizontalHeader()->setSectionResizeMode(C_PROXY, QHeaderView::Stretch);
    const QList<QPair<int, int>> widths = {{C_STT, 44}, {C_NAME, 120}, {C_SERIAL, 140}, {C_MODEL, 90}, {C_NET, 170},
                                           {C_TEST, 220}, {C_IP, 170}, {C_TRAFFIC, 170}, {C_ACT, 110}};
    for (const auto &cw : widths)
        m_table->setColumnWidth(cw.first, cw.second);
    lay->addWidget(m_table, 1);
    auto *tip = new QLabel("Không chọn dòng nào = nút \"(máy chọn)\" làm cho TẤT CẢ máy. Bấm đúp ô Proxy để sửa. "
                           "Chuột phải 1 dòng: cấp lại, kiểm tra, check proxy, xem màn hình.");
    tip->setStyleSheet("color:#666");
    lay->addWidget(tip);

    auto *timer = new QTimer(this);
    connect(timer, &QTimer::timeout, this, &NetWindow::refreshStatus);
    timer->start(1500);
}

void NetWindow::saveOpts()
{
    QSettings st("PhoneWall", "PhoneWall");
    st.setValue("net_parallel", m_parallel->value());
    st.setValue("net_delay", m_delay->value());
    st.setValue("net_auto_vpn", m_autoVpn->isChecked() ? "true" : "false");
    st.setValue("net_test_after", m_testAfter->isChecked() ? "true" : "false");
    m_wall->setNetAuto(m_autoRe->isChecked());
    const int n = m_perRelay->value();
    if (n != m_net->perRelay())
        std::thread([this, n] { m_net->setPerRelay(n); }).detach();
}

void NetWindow::setCell(const QString &serial, int col, const QString &text, const QString &color)
{
    const int r = m_serials.indexOf(serial);
    if (r < 0)
        return;
    QTableWidgetItem *it = m_table->item(r, col);
    if (!it) {
        it = new QTableWidgetItem;
        m_table->setItem(r, col, it);
    }
    m_filling = true;
    if (it->text() != text) {
        it->setText(text);
        it->setToolTip(text);
    }
    if (!color.isEmpty())
        it->setForeground(QColor(color));
    m_filling = false;
}

QStringList NetWindow::selected() const
{
    QList<int> rows;
    for (const QModelIndex &i : m_table->selectionModel()->selectedRows())
        rows << i.row();
    std::sort(rows.begin(), rows.end());
    if (rows.isEmpty())
        return m_serials;
    QStringList out;
    for (int r : rows)
        out << m_serials.value(r);
    return out;
}

void NetWindow::updateCount()
{
    const int n = m_table->selectionModel()->selectedRows().size();
    m_countLbl->setText(QString("Tổng: %1 máy   ·   Đã chọn: %2").arg(m_serials.size())
                            .arg(n ? QString("%1 máy").arg(n) : QString("0 (= tất cả)")));
}

void NetWindow::selectTicked()
{
    m_table->clearSelection();
    const auto mode = m_table->selectionMode();
    m_table->setSelectionMode(QAbstractItemView::MultiSelection);
    for (int r = 0; r < m_serials.size(); ++r)
        if (m_wall->isTicked(m_serials[r]))
            m_table->selectRow(r);
    m_table->setSelectionMode(mode);
}

void NetWindow::reload()
{
    m_serials = m_wall->serials();
    m_filling = true;
    m_table->setRowCount(m_serials.size());
    for (int r = 0; r < m_serials.size(); ++r) {
        const QString s = m_serials[r];
        const QHash<int, QString> vals = {{C_STT, QString::number(r + 1)}, {C_NAME, m_wall->label(m_wall->device(s))},
                                          {C_SERIAL, s}, {C_MODEL, ""}, {C_NET, ""}, {C_TEST, ""},
                                          {C_PROXY, m_net->proxyRaw(s)}, {C_IP, ""}, {C_TRAFFIC, ""}};
        for (auto it = vals.begin(); it != vals.end(); ++it) {
            auto *item = new QTableWidgetItem(it.value());
            if (it.key() != C_PROXY)
                item->setFlags(item->flags() & ~Qt::ItemIsEditable);
            m_table->setItem(r, it.key(), item);
        }
        if (m_checks.contains(s)) {
            m_table->item(r, C_IP)->setText(m_checks[s].second);
            m_table->item(r, C_IP)->setForeground(QColor(m_checks[s].first ? "#2e7d32" : "#d32f2f"));
        }
        auto *box = new QWidget;
        auto *hl = new QHBoxLayout(box);
        hl->setContentsMargins(2, 0, 2, 0);
        auto *bc = new QPushButton("Cấp");
        bc->setStyleSheet("QPushButton{background:#d4edda; border:1px solid #bbb; border-radius:3px; padding:1px 8px}");
        connect(bc, &QPushButton::clicked, this, [this, s] { batch("Cấp mạng", {s}, [this](const QString &x) { return connectJob(x); }); });
        auto *bd = new QPushButton("Ngắt");
        bd->setStyleSheet("QPushButton{background:#f8d7da; border:1px solid #bbb; border-radius:3px; padding:1px 8px}");
        connect(bd, &QPushButton::clicked, this, [this, s] { disconnectSel(false, {s}); });
        hl->addWidget(bc);
        hl->addWidget(bd);
        m_table->setCellWidget(r, C_ACT, box);
    }
    markDuplicates();
    m_filling = false;
    updateCount();
    refreshStatus();
    // model đọc ở luồng phụ
    QPointer<NetWindow> self(this);
    const QStringList serials = m_serials;
    UsbNet *net = m_net;
    std::thread([self, serials, net] {
        for (const QString &s : serials) {
            const QString m = net->model(s);
            QMetaObject::invokeMethod(qApp, [self, s, m] { if (self) self->setCell(s, C_MODEL, m); }, Qt::QueuedConnection);
        }
    }).detach();
}

void NetWindow::refreshStatus()
{
    if (!isVisible())
        return;
    QPointer<NetWindow> self(this);
    UsbNet *net = m_net;
    const QStringList serials = m_serials;
    static std::atomic<bool> running{false};
    if (running.exchange(true))
        return;
    std::thread([self, net, serials] {                           // đọc file trạng thái ở luồng phụ
        const int n = net->relaysRunning();
        QList<std::tuple<QString, UsbNet::State, QString>> rows;
        for (const QString &s : serials)
            rows.append(std::make_tuple(s, net->deviceState(s), net->traffic(s)));
        QMetaObject::invokeMethod(qApp, [self, n, rows] {
            running = false;
            if (!self)
                return;
            self->m_relayLbl->setText(n ? QString("Relay: %1 chạy").arg(n) : QString("Relay: TẮT"));
            self->m_relayLbl->setStyleSheet(QString("font-weight:bold; color:%1").arg(n ? "#2e7d32" : "#d32f2f"));
            static const QHash<QString, QString> colors = {{"ok", "#2e7d32"}, {"wait", "#f57f17"}, {"busy", "#1e88e5"},
                                                           {"lost", "#d32f2f"}, {"error", "#d32f2f"},
                                                           {"relay_off", "#d32f2f"}, {"none", "#888"}};
            for (const auto &r : rows) {
                self->setCell(std::get<0>(r), C_NET, std::get<1>(r).text, colors.value(std::get<1>(r).code));
                self->setCell(std::get<0>(r), C_TRAFFIC, std::get<2>(r));
            }
        }, Qt::QueuedConnection);
    }).detach();
}

void NetWindow::itemChanged(QTableWidgetItem *it)
{
    if (m_filling || it->column() != C_PROXY)
        return;
    const QString s = m_serials.value(it->row());
    const QString text = it->text().trimmed();
    auto p = m_net->setProxy(s, text);
    m_filling = true;
    if (!text.isEmpty() && !p) {
        it->setForeground(QColor("#d32f2f"));
        m_wall->log(QString("%1: proxy sai định dạng: %2").arg(s, text));
    } else {
        it->setText(p ? p->raw : QString());
        it->setForeground(QColor("#000"));
        markDuplicates();
        if (p && !it->toolTip().isEmpty())
            m_wall->log(QString("⚠ %1: proxy này đang gán cho máy khác (ô tô đỏ)").arg(s));
        m_checks.remove(s);
        setCell(s, C_IP, "");
    }
    m_filling = false;
}

void NetWindow::batch(const QString &title, const QStringList &serials, std::function<Outcome(const QString &)> fn, int par)
{
    if (serials.isEmpty())
        return;
    if (!par)
        par = m_parallel->value() ? m_parallel->value() : int(serials.size());
    QList<Device *> devs;
    for (const QString &s : serials)
        if (Device *d = m_wall->device(s))
            devs << d;
    QPointer<NetWindow> self(this);
    m_wall->runBatch("🌐 " + title, devs, [fn](Device *d) { return fn(d->serial); }, par,
                     [self](Device *d, Outcome r) {
                         if (self)
                             self->setCell(d->serial, C_TEST, (r.first ? "✔ " : "✘ ") + r.second);
                     }, m_delay->value());
}

Outcome NetWindow::connectJob(const QString &s)
{
    QPointer<NetWindow> self(this);
    const bool autoVpn = m_autoVpn->isChecked(), test = m_testAfter->isChecked();
    return m_net->connect(s, autoVpn, test, [self, s](const QString &m) {
        QMetaObject::invokeMethod(qApp, [self, s, m] { if (self) self->setCell(s, C_TEST, "… " + m); }, Qt::QueuedConnection);
    });
}

void NetWindow::connectSel() { batch("Cấp mạng", selected(), [this](const QString &s) { return connectJob(s); }); }

void NetWindow::disconnectSel(bool ask, QStringList sel)
{
    if (sel.isEmpty())
        sel = selected();
    if (ask && sel.size() > 1 &&
        QMessageBox::question(this, "Ngắt mạng", QString("Ngắt mạng USB của %1 máy?").arg(sel.size())) != QMessageBox::Yes)
        return;
    UsbNet *net = m_net;
    batch("Ngắt mạng", sel, [net](const QString &s) { return net->disconnect(s); });
}

void NetWindow::testSel()
{
    UsbNet *net = m_net;
    batch("Kiểm tra mạng", selected(), [net](const QString &s) { return net->testNet(s); });
}

void NetWindow::importProxy()
{
    QDialog dlg(this);
    dlg.setWindowTitle("Nhập proxy");
    dlg.resize(560, 420);
    auto *v = new QVBoxLayout(&dlg);
    v->addWidget(new QLabel("Mỗi dòng 1 proxy: ip:port  ·  ip:port:user:pass  ·  user:pass@ip:port  ·  user:pass:ip:port  ·  "
                            "http:// · socks5:// · socks4://..."));
    auto *edit = new QPlainTextEdit;
    edit->setPlaceholderText("Ví dụ (mỗi máy 1 dòng):\n200.229.24.103:19166:hoang123:hoang123\n"
                             "200.229.24.104:19167:hoang123:hoang123\n\n"
                             "Cũng nhận: ip:port  ·  user:pass@ip:port  ·  ip:port@user:pass  ·  user:pass:ip:port\n"
                             "Ghi loại ở đầu dòng nếu biết: http://...  socks5://...  socks4://...\n"
                             "và dòng cách nhau bằng dấu cách / tab / | (copy từ Excel)");
    v->addWidget(edit, 1);
    const QString poolPath = m_net->dir() + "/proxy_list_pw.txt";   // proxy dư (chưa gán máy nào) lần trước
    {
        QFile pf(poolPath);
        if (pf.open(QIODevice::ReadOnly))
            edit->setPlainText(QString::fromUtf8(pf.readAll()).trimmed());
    }
    auto *h = new QHBoxLayout;
    auto *bfile = new QPushButton("Mở file .txt...");
    h->addWidget(bfile);
    h->addWidget(new QLabel("Loại:"));
    auto *ptype = new QComboBox;
    ptype->addItem("Tự nhận (khi Check)", "http");
    ptype->addItem("HTTP", "http");
    ptype->addItem("SOCKS5", "socks5");
    ptype->addItem("SOCKS4", "socks4");
    ptype->setToolTip("Dòng có ghi sẵn http:// socks5:// socks4:// thì theo dòng đó.\n"
                      "Không biết loại: để Tự nhận rồi bấm Check proxy — tool tự thử HTTP / SOCKS5 / SOCKS4 và ghi lại loại đúng.");
    h->addWidget(ptype);
    h->addStretch(1);
    v->addLayout(h);
    auto *onlyErr = new QCheckBox("Chỉ cấp cho máy lỗi: bỏ proxy đã cấp, máy chưa có proxy / proxy die / proxy trùng mới nhận proxy mới");
    onlyErr->setChecked(true);
    onlyErr->setToolTip("Dán lại cả danh sách cũng được: proxy nào đã gán cho máy thì tự bỏ, proxy còn lại cấp cho máy lỗi.\n"
                        "Proxy die = bấm Check proxy trước để biết.\n"
                        "Bỏ tick = điền lại tất cả máy theo thứ tự (thay proxy cũ).");
    v->addWidget(onlyErr);
    auto *autoCap = new QCheckBox("Cấp mạng luôn cho máy vừa nhận proxy (máy chưa cấp)");
    autoCap->setChecked(true);
    v->addWidget(autoCap);
    const int nSel = m_table->selectionModel()->selectedRows().size();
    v->addWidget(new QLabel(nSel ? QString("Áp cho: %1 máy đang chọn").arg(nSel) : QString("Áp cho: TẤT CẢ %1 máy").arg(m_serials.size())));
    auto *info = new QLabel;
    info->setStyleSheet("color:#666");
    v->addWidget(info);
    connect(edit, &QPlainTextEdit::textChanged, &dlg, [edit, info] {
        int good = 0, bad = 0;
        for (const QString &l : edit->toPlainText().split('\n')) {
            if (Tools::parseProxy(l))
                ++good;
            else if (!l.trimmed().isEmpty())
                ++bad;
        }
        info->setText(QString("%1 proxy hợp lệ").arg(good) + (bad ? QString(", %1 dòng sai (bỏ qua)").arg(bad) : QString()));
    });
    emit edit->textChanged();                                   // đếm luôn danh sách lưu sẵn
    connect(bfile, &QPushButton::clicked, &dlg, [&dlg, edit] {
        const QString path = QFileDialog::getOpenFileName(&dlg, "Chọn file proxy", "", "Text (*.txt);;Tất cả (*.*)");
        QFile f(path);
        if (!path.isEmpty() && f.open(QIODevice::ReadOnly))
            edit->setPlainText(QString::fromUtf8(f.readAll()));
    });
    auto *bb = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    bb->button(QDialogButtonBox::Ok)->setText("Điền vào bảng");
    connect(bb, &QDialogButtonBox::accepted, &dlg, &QDialog::accept);
    connect(bb, &QDialogButtonBox::rejected, &dlg, &QDialog::reject);
    v->addWidget(bb);
    if (dlg.exec() != QDialog::Accepted)
        return;
    const QString def = ptype->currentData().toString();
    QList<Tools::Proxy> proxies;
    for (const QString &l : edit->toPlainText().split('\n'))
        if (auto p = Tools::parseProxy(l, def))
            proxies << *p;
    if (proxies.isEmpty())
        return;
    QStringList targets = selected();
    auto isDead = [this](const QString &s) { return m_checks.contains(s) && !m_checks[s].first; };
    // proxy đang dùng (máy có proxy, không die) và proxy đã biết là die
    QSet<QString> inUse, deadKeys;
    QHash<QString, QString> owner;                              // key → máy đầu tiên dùng
    for (const QString &s : m_serials) {
        const QString k = proxyKey(m_net->proxyRaw(s));
        if (k.isEmpty())
            continue;
        if (isDead(s)) {
            deadKeys.insert(k);
            continue;
        }
        inUse.insert(k);
        if (!owner.contains(k))
            owner[k] = s;
    }
    if (onlyErr->isChecked()) {
        // máy lỗi = chưa có proxy / proxy die / proxy trùng với máy đứng trước
        QStringList t2;
        for (const QString &s : targets) {
            const QString k = proxyKey(m_net->proxyRaw(s));
            if (k.isEmpty() || isDead(s) || owner.value(k) != s)
                t2 << s;
        }
        targets = t2;
    }
    // proxy mới: bỏ trùng trong danh sách, bỏ proxy die, bỏ proxy đang gán cho máy (không nằm trong nhóm được điền)
    QSet<QString> blocked = deadKeys, seen;
    for (const QString &s : m_serials)
        if (!targets.contains(s) || onlyErr->isChecked())
            if (const QString k = proxyKey(m_net->proxyRaw(s)); !k.isEmpty() && !isDead(s))
                blocked.insert(k);
    QList<Tools::Proxy> fresh;
    int dupList = 0, dupUsed = 0, dupDead = 0;
    for (const Tools::Proxy &p : proxies) {
        const QString k = proxyKey(p.raw);
        if (seen.contains(k)) {
            ++dupList;
            continue;
        }
        seen.insert(k);
        if (deadKeys.contains(k)) {
            ++dupDead;
            continue;
        }
        if (blocked.contains(k)) {
            ++dupUsed;
            continue;
        }
        fresh << p;
    }
    // mỗi máy 1 proxy, KHÔNG quay vòng (quay vòng = 1 proxy cho 2 máy)
    const int n = std::min(fresh.size(), targets.size());
    QStringList got;
    for (int i = 0; i < n; ++i) {
        m_net->setProxy(targets[i], fresh[i].raw);
        m_checks.remove(targets[i]);
        got << targets[i];
    }
    // máy còn lại không có proxy mới: proxy cũ trùng với proxy vừa điền thì bỏ
    QSet<QString> assigned;
    for (int i = 0; i < n; ++i)
        assigned.insert(proxyKey(fresh[i].raw));
    int cleared = 0;
    for (int i = n; i < targets.size(); ++i)
        if (assigned.contains(proxyKey(m_net->proxyRaw(targets[i])))) {
            m_net->setProxy(targets[i], "");
            m_checks.remove(targets[i]);
            ++cleared;
        }
    // lưu proxy dư (chưa gán máy nào) → lần sau mở Nhập proxy là có sẵn
    QStringList left;
    for (int i = n; i < fresh.size(); ++i)
        left << fresh[i].raw;
    {
        QFile pf(poolPath);
        if (pf.open(QIODevice::WriteOnly | QIODevice::Truncate))
            pf.write((left.join('\n') + (left.isEmpty() ? "" : "\n")).toUtf8());
    }
    reload();
    QString msg = QString("🌐 Đã cấp %1 proxy mới cho %1 máy").arg(n);
    if (dupUsed)
        msg += QString(" · bỏ %1 proxy đã cấp cho máy").arg(dupUsed);
    if (dupDead)
        msg += QString(" · bỏ %1 proxy die").arg(dupDead);
    if (dupList)
        msg += QString(" · bỏ %1 dòng trùng").arg(dupList);
    if (targets.size() > n)
        msg += QString(" · %1 máy vẫn THIẾU proxy%2").arg(targets.size() - n)
                   .arg(cleared ? QString(" (%1 máy bị bỏ proxy trùng)").arg(cleared) : QString());
    if (!left.isEmpty())
        msg += QString(" · còn dư %1 proxy (đã lưu, lần sau Nhập proxy có sẵn)").arg(left.size());
    m_wall->log(msg + ". Máy đang có mạng được áp proxy mới ngay.");
    if (autoCap->isChecked()) {
        QStringList toCap;
        for (const QString &s : got)
            if (!m_net->wanted(s))
                toCap << s;
        if (!toCap.isEmpty())
            batch("Cấp mạng", toCap, [this](const QString &x) { return connectJob(x); });
    }
}

Outcome NetWindow::checkJob(const QString &s)
{
    auto p = Tools::parseProxy(m_net->proxyRaw(s));
    if (!p)
        return {false, "chưa có proxy"};
    QPointer<NetWindow> self(this);
    QMetaObject::invokeMethod(qApp, [self, s] { if (self) self->setCell(s, C_IP, "… đang check"); }, Qt::QueuedConnection);
    QString ip, ptype;
    int ms = 0;
    Outcome r = UsbNet::checkProxy(*p, &ip, &ms, &ptype);
    if (r.first && ptype != p->type)                         // tự nhận loại proxy đúng (HTTP / SOCKS5 / SOCKS4)
        m_net->setProxy(s, Tools::proxyRawAs(*p, ptype));
    const QString tname = ptype == "socks5" ? " · SOCKS5" : ptype == "socks4" ? " · SOCKS4" : " · HTTP";
    const QString txt = r.first ? QString("✔ %1 · %2ms%3").arg(ip).arg(ms).arg(tname)
                                : "✘ DIE: " + r.second;
    QMetaObject::invokeMethod(qApp, [self, s, txt, ok = r.first] {
        if (!self)
            return;
        self->m_checks[s] = {ok, txt};
        self->setCell(s, C_IP, txt, ok ? "#2e7d32" : "#d32f2f");
    }, Qt::QueuedConnection);
    return {r.first, "proxy " + txt};
}

void NetWindow::checkSel()
{
    QStringList sel;
    for (const QString &s : selected())
        if (!m_net->proxyRaw(s).isEmpty())
            sel << s;
    if (sel.isEmpty()) {
        m_wall->log("Chưa có máy nào có proxy");
        return;
    }
    batch("Check proxy", sel, [this](const QString &s) { return checkJob(s); }, 30);   // check từ PC → nhiều cùng lúc
}

// Cấp proxy THẲNG trên điện thoại (không qua cáp/relay): điền vào SocksDroid, máy đi bằng WiFi/4G của chính nó.
// SocksDroid chỉ chạy SOCKS5 → proxy HTTP/SOCKS4 thì báo, không điền bừa. KHÔNG bật ON (bạn kiểm tra rồi bật tay).
Outcome NetWindow::directJob(const QString &s)
{
    auto p = Tools::parseProxy(m_net->proxyRaw(s));
    if (!p)
        return {false, "chưa có proxy"};
    if (p->type != "socks5") {
        QString ip, pt;
        int ms = 0;
        if (UsbNet::checkProxy(*p, &ip, &ms, &pt).first && pt != p->type) {   // chưa rõ loại → check để biết
            m_net->setProxy(s, Tools::proxyRawAs(*p, pt));
            p = Tools::parseProxy(m_net->proxyRaw(s));
        }
        if (!p || p->type != "socks5")
            return {false, QString("proxy là %1 — SocksDroid chỉ nhận SOCKS5").arg(p && p->type == "socks4" ? "SOCKS4" : "HTTP")};
    }
    QPointer<NetWindow> self(this);
    Outcome r = Tools::fillSocksDroid(s, *p, false, [self, s](const QString &m) {
        QMetaObject::invokeMethod(qApp, [self, s, m] { if (self) self->setCell(s, C_TEST, "… " + m); }, Qt::QueuedConnection);
    });
    if (r.first) {
        Tools::saveProxyAssignment(s, m_net->model(s), *p);
        r.second = "đã điền SocksDroid " + p->host + ":" + QString::number(p->port) + " (chưa bật ON)";
    }
    return r;
}

void NetWindow::directSel(QStringList sel)
{
    if (sel.isEmpty())
        sel = selected();
    QStringList ok;
    for (const QString &s : sel)
        if (!m_net->proxyRaw(s).isEmpty())
            ok << s;
    if (ok.isEmpty()) {
        m_wall->log("Các máy chọn chưa có proxy (bấm Nhập proxy trước)");
        return;
    }
    if (ok.size() > 1 && QMessageBox::question(this, "Cấp trực tiếp",
            QString("Điền proxy vào SocksDroid trên %1 máy?\n\n"
                    "• Máy đi mạng bằng WiFi/4G của chính nó, không qua cáp.\n"
                    "• Chỉ proxy SOCKS5 (SocksDroid không nhận HTTP).\n"
                    "• Không bật ON — kiểm tra rồi bật tay.").arg(ok.size())) != QMessageBox::Yes)
        return;
    batch("Cấp trực tiếp (SocksDroid)", ok, [this](const QString &s) { return directJob(s); });
}

// tô đỏ ô Proxy của các máy dùng chung 1 proxy
int NetWindow::markDuplicates()
{
    QHash<QString, QList<int>> rows;
    for (int r = 0; r < m_serials.size(); ++r)
        if (const QString k = proxyKey(m_net->proxyRaw(m_serials[r])); !k.isEmpty())
            rows[k] << r;
    const bool was = m_filling;
    m_filling = true;
    int dup = 0;
    for (auto it = rows.begin(); it != rows.end(); ++it) {
        const bool d = it.value().size() > 1;
        QStringList nums;
        for (int r : it.value())
            nums << "#" + QString::number(r + 1);
        for (int r : it.value()) {
            QTableWidgetItem *item = m_table->item(r, C_PROXY);
            if (!item)
                continue;
            item->setBackground(d ? QColor("#ffcdd2") : QBrush());
            item->setToolTip(d ? "TRÙNG proxy với máy " + nums.join(", ") + " — bấm 'Bỏ proxy trùng'" : QString());
        }
        if (d)
            dup += it.value().size() - 1;
    }
    m_filling = was;
    return dup;
}

void NetWindow::removeDuplicates()
{
    QSet<QString> seen;
    int n = 0;
    for (const QString &s : m_serials) {
        const QString k = proxyKey(m_net->proxyRaw(s));
        if (k.isEmpty())
            continue;
        if (seen.contains(k)) {                              // giữ máy đầu tiên, máy sau bỏ proxy
            m_net->setProxy(s, "");
            m_checks.remove(s);
            ++n;
        } else {
            seen.insert(k);
        }
    }
    reload();
    m_wall->log(n ? QString("🌐 Đã bỏ proxy ở %1 máy bị trùng (giữ máy đứng trước). Nhập proxy mới cho các máy đó.").arg(n)
                  : QString("🌐 Không có proxy trùng"));
}

void NetWindow::removeDead()
{
    QStringList dead;
    for (auto it = m_checks.begin(); it != m_checks.end(); ++it)
        if (!it.value().first && !m_net->proxyRaw(it.key()).isEmpty())
            dead << it.key();
    if (dead.isEmpty()) {
        m_wall->log("Không có proxy die (bấm Check proxy trước)");
        return;
    }
    for (const QString &s : dead) {
        m_net->setProxy(s, "");
        m_checks.remove(s);
    }
    reload();
    m_wall->log(QString("🌐 Đã xoá %1 proxy die (các máy đó đi mạng thẳng của PC)").arg(dead.size()));
}

void NetWindow::clearProxySel()
{
    const QStringList sel = selected();
    if (sel.size() > 1 && QMessageBox::question(this, "Xoá proxy", QString("Xoá proxy của %1 máy? (máy sẽ đi mạng thẳng của PC)")
                                                                     .arg(sel.size())) != QMessageBox::Yes)
        return;
    for (const QString &s : sel) {
        m_net->setProxy(s, "");
        m_checks.remove(s);
    }
    reload();
}

void NetWindow::ctxMenu(const QPoint &pos)
{
    const int r = m_table->rowAt(pos.y());
    if (r < 0)
        return;
    const QString s = m_serials.value(r);
    UsbNet *net = m_net;
    QMenu m(this);
    m.addAction("Cấp lại", this, [this, s] { batch("Cấp mạng", {s}, [this](const QString &x) { return connectJob(x); }); });
    m.addAction("Ngắt", this, [this, s] { disconnectSel(false, {s}); });
    m.addAction("Kiểm tra mạng", this, [this, s, net] { batch("Kiểm tra mạng", {s}, [net](const QString &x) { return net->testNet(x); }); });
    m.addAction("🔁 Khởi động lại máy này", this, [this, s] {
        if (Device *d = m_wall->device(s))
            m_wall->rebootDevices({d});
    });
    m.addSeparator();
    m.addAction("Check proxy dòng này", this, [this, s] { batch("Check proxy", {s}, [this](const QString &x) { return checkJob(x); }); });
    m.addAction("Cấp trực tiếp → điền vào SocksDroid", this, [this, s] { directSel({s}); });
    m.addAction("Xoá proxy dòng này", this, [this, s] {
        m_net->setProxy(s, "");
        m_checks.remove(s);
        reload();
    });
    m.addSeparator();
    m.addAction("Xem màn hình máy", this, [this, s] {
        if (Device *d = m_wall->device(s))
            m_wall->setActive(d);
        m_wall->raise();
        m_wall->activateWindow();
    });
    m.exec(m_table->viewport()->mapToGlobal(pos));
}

void NetWindow::showHelp()
{
    QMessageBox box(this);
    box.setWindowTitle("Hướng dẫn — Mạng USB");
    box.setTextFormat(Qt::RichText);
    box.setText(QString::fromUtf8(kNetHelp) + "<p>Python đang dùng: <code>" + m_net->pythonInfo().toHtmlEscaped() + "</code></p>");
    box.exec();
}

// =====================================================================================
// ProxyDialog — điền proxy vào SocksDroid (app đã mở sẵn trên máy)
// =====================================================================================
ProxyDialog::ProxyDialog(MainWindow *w) : QDialog(w), m_wall(w)
{
    setWindowTitle("Điền proxy vào SocksDroid (app đã mở sẵn trên máy)");
    resize(660, 580);
    QSettings st("PhoneWall", "PhoneWall");
    auto *lay = new QVBoxLayout(this);
    auto *fr = new QHBoxLayout;
    m_path = new QLineEdit;
    m_path->setReadOnly(true);
    m_path->setPlaceholderText("Chọn file .txt, mỗi dòng: ip:port:user:pass");
    auto *b = new QPushButton("Chọn file...");
    connect(b, &QPushButton::clicked, this, &ProxyDialog::choose);
    fr->addWidget(m_path, 1);
    fr->addWidget(b);
    lay->addLayout(fr);
    m_info = new QLabel("Định dạng: ip:port:user:pass (vd 23.95.45.17:11421:hoang123:hoang123)  ·  ip:port  ·  user:pass@ip:port");
    m_info->setStyleSheet("color:#666");
    lay->addWidget(m_info);

    auto *sr = new QHBoxLayout;
    sr->addWidget(new QLabel("Bắt đầu từ proxy số:"));
    m_start = new QSpinBox;
    m_start->setRange(1, 100000);
    connect(m_start, &QSpinBox::valueChanged, this, &ProxyDialog::assign);
    sr->addWidget(m_start);
    sr->addStretch(1);
    auto *b1 = new QPushButton("Tick hết");
    connect(b1, &QPushButton::clicked, this, [this] { checkAll(true); });
    auto *b2 = new QPushButton("Bỏ tick");
    connect(b2, &QPushButton::clicked, this, [this] { checkAll(false); });
    auto *b3 = new QPushButton("= máy đang tick ở màn hình chính");
    connect(b3, &QPushButton::clicked, this, &ProxyDialog::checkFromWall);
    sr->addWidget(b1);
    sr->addWidget(b2);
    sr->addWidget(b3);
    lay->addLayout(sr);

    m_table = new QTableWidget(0, 3);
    m_table->setHorizontalHeaderLabels({"Máy", "Serial", "Proxy sẽ điền"});
    m_table->horizontalHeader()->setStretchLastSection(true);
    m_table->verticalHeader()->setVisible(false);
    m_table->setEditTriggers(QAbstractItemView::NoEditTriggers);
    m_table->setSelectionMode(QAbstractItemView::NoSelection);
    lay->addWidget(m_table, 1);
    m_serials = w->serials();
    m_table->blockSignals(true);
    for (int i = 0; i < m_serials.size(); ++i) {
        m_table->insertRow(i);
        auto *it = new QTableWidgetItem(QString("#%1 %2").arg(i + 1).arg(w->label(w->device(m_serials[i]))));
        it->setFlags(it->flags() | Qt::ItemIsUserCheckable);
        it->setCheckState(w->isTicked(m_serials[i]) ? Qt::Checked : Qt::Unchecked);
        m_table->setItem(i, 0, it);
        m_table->setItem(i, 1, new QTableWidgetItem(m_serials[i]));
        m_table->setItem(i, 2, new QTableWidgetItem(""));
    }
    m_table->blockSignals(false);
    m_table->resizeColumnsToContents();
    connect(m_table, &QTableWidget::itemChanged, this, [this] { assign(); });

    auto *note = new QLabel("ℹ Mở sẵn app SocksDroid trên các máy. Tool không tắt/mở lại app, chỉ đưa app lên màn hình nếu đang ở nền,\n"
                            "rồi điền Server IP, Port, Username, Password theo file.");
    note->setStyleSheet("color:#1a73e8");
    lay->addWidget(note);
    m_autoStart = new QCheckBox("Bật kết nối (ON) sau khi điền  — mặc định TẮT: điền xong để bạn kiểm tra rồi tự bật");
    m_autoStart->setChecked(st.value("proxy_autostart_v2", "false").toString() == "true");
    lay->addWidget(m_autoStart);
    m_delUsed = new QCheckBox("Điền xong máy nào thì XOÁ dòng proxy đó khỏi file (chép sang ..._dadung.txt) → lần sau máy khác lấy dòng tiếp theo");
    m_delUsed->setChecked(st.value("proxy_delused", "true").toString() == "true");
    m_delUsed->setToolTip("Máy điền lỗi thì dòng proxy vẫn giữ trong file, lần sau dùng cho máy khác.");
    connect(m_delUsed, &QCheckBox::toggled, this, [this](bool on) { if (on) m_start->setValue(1); });
    lay->addWidget(m_delUsed);
    m_pause = new QCheckBox("Tạm dừng hình máy đang điền (máy đỡ lag, điền chính xác hơn)");
    m_pause->setChecked(st.value("proxy_pause", "true").toString() == "true");
    lay->addWidget(m_pause);
    auto *pr = new QHBoxLayout;
    pr->addWidget(new QLabel("Số máy điền cùng lúc:"));
    m_par = new QSpinBox;
    m_par->setRange(1, 20);
    m_par->setValue(st.value("proxy_parallel", 3).toInt());
    pr->addWidget(m_par);
    pr->addWidget(new QLabel("  (máy yếu / hay lag: để 1–3)"));
    pr->addStretch(1);
    lay->addLayout(pr);
    auto *btns = new QDialogButtonBox(QDialogButtonBox::Ok | QDialogButtonBox::Cancel);
    btns->button(QDialogButtonBox::Ok)->setText("Điền proxy");
    connect(btns, &QDialogButtonBox::accepted, this, &ProxyDialog::ok);
    connect(btns, &QDialogButtonBox::rejected, this, &QDialog::reject);
    lay->addWidget(btns);

    const QString last = st.value("proxy_file").toString();
    if (!last.isEmpty() && QFileInfo::exists(last)) {
        load(last);
        // chế độ xoá dòng: file chỉ còn proxy chưa dùng → luôn bắt đầu từ dòng 1
        m_start->setValue(m_delUsed->isChecked() ? 1 : std::max(1, st.value("proxy_next", 1).toInt()));
    }
    assign();
}

void ProxyDialog::choose()
{
    const QString path = QFileDialog::getOpenFileName(this, "Chọn file proxy", m_path->text(), "Text (*.txt);;Tất cả (*.*)");
    if (path.isEmpty())
        return;
    load(path);
    m_start->setValue(1);
    assign();
}

void ProxyDialog::load(const QString &path)
{
    int bad = 0;
    m_proxies = Tools::loadProxyFile(path, &bad);
    m_path->setText(path);
    m_info->setText(QString("Đọc được %1 proxy").arg(m_proxies.size()) + (bad ? QString(", bỏ qua %1 dòng sai định dạng").arg(bad) : QString()));
}

void ProxyDialog::checkAll(bool v)
{
    for (int i = 0; i < m_table->rowCount(); ++i)
        m_table->item(i, 0)->setCheckState(v ? Qt::Checked : Qt::Unchecked);
}

void ProxyDialog::checkFromWall()
{
    for (int i = 0; i < m_serials.size(); ++i)
        m_table->item(i, 0)->setCheckState(m_wall->isTicked(m_serials[i]) ? Qt::Checked : Qt::Unchecked);
}

QList<QPair<QString, Tools::Proxy>> ProxyDialog::plan() const
{
    QList<QPair<QString, Tools::Proxy>> out;
    int idx = m_start->value() - 1;
    for (int i = 0; i < m_serials.size(); ++i)
        if (m_table->item(i, 0)->checkState() == Qt::Checked) {
            if (idx < m_proxies.size())
                out.append({m_serials[i], m_proxies[idx]});
            ++idx;
        }
    return out;
}

int ProxyDialog::missingCount() const
{
    int n = 0, idx = m_start->value() - 1;
    for (int i = 0; i < m_serials.size(); ++i)
        if (m_table->item(i, 0)->checkState() == Qt::Checked)
            n += (idx++ >= m_proxies.size());
    return n;
}

void ProxyDialog::assign()
{
    m_table->blockSignals(true);
    int idx = m_start->value() - 1;
    for (int i = 0; i < m_table->rowCount(); ++i) {
        QTableWidgetItem *cell = m_table->item(i, 2);
        if (m_table->item(i, 0)->checkState() == Qt::Checked) {
            if (idx < m_proxies.size()) {
                cell->setText(QString("%1. %2").arg(idx + 1).arg(m_proxies[idx].raw));
                cell->setForeground(QColor("#000"));
            } else {
                cell->setText(m_proxies.isEmpty() ? "(chưa chọn file)" : "⚠ hết proxy trong file");
                cell->setForeground(QColor("#d32f2f"));
            }
            ++idx;
        } else {
            cell->setText("");
        }
    }
    m_table->blockSignals(false);
}

void ProxyDialog::ok()
{
    const auto p = plan();
    const int missing = missingCount();
    if (p.isEmpty() && !missing) {
        QMessageBox::information(this, "Chưa chọn máy", "Hãy tick ít nhất 1 máy.");
        return;
    }
    if (p.isEmpty()) {
        QMessageBox::information(this, "Thiếu proxy", "Không còn proxy nào trong file cho các máy đã tick.");
        return;
    }
    if (missing && QMessageBox::question(this, "Thiếu proxy",
                                         QString("%1 máy không còn proxy trong file. Vẫn điền cho %2 máy kia?")
                                             .arg(missing).arg(p.size())) != QMessageBox::Yes)
        return;
    QSettings st("PhoneWall", "PhoneWall");
    st.setValue("proxy_file", m_path->text());
    st.setValue("proxy_pause", m_pause->isChecked() ? "true" : "false");
    st.setValue("proxy_autostart_v2", m_autoStart->isChecked() ? "true" : "false");
    st.setValue("proxy_parallel", m_par->value());
    st.setValue("proxy_delused", m_delUsed->isChecked() ? "true" : "false");
    st.setValue("proxy_next", m_delUsed->isChecked() ? 1 : m_start->value() + p.size() + missing);
    accept();
}
