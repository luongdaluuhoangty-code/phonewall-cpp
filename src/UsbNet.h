// UsbNet.h — "Mạng USB": cấp mạng cho điện thoại qua cáp USB, mỗi máy 1 proxy riêng.
// Dùng chung usbnet.json với bản Python; cấu hình relay dùng file RIÊNG usbnet_relay_config_pw.json.
// Relay (usbnet_relay.py) chạy thành TIẾN TRÌNH RIÊNG bằng Python: lỗi/bận mạng không làm giật phần xem máy,
// tắt PhoneWall máy vẫn có mạng.
#pragma once
#include "Tools.h"

#include <QHash>
#include <QJsonObject>
#include <QMutex>
#include <QRecursiveMutex>
#include <QSet>
#include <QString>
#include <QStringList>

class UsbNet
{
public:
    explicit UsbNet(LogFn log);

    static const int kBasePort = 31500;
    QString dir() const;

    // proxy
    QString proxyRaw(const QString &serial);
    std::optional<Tools::Proxy> setProxy(const QString &serial, const QString &raw);
    static Outcome checkProxy(const Tools::Proxy &p, QString *ip, int *ms, QString *ptype, int timeoutMs = 10000);

    // relay
    int perRelay();
    void setPerRelay(int n);
    Outcome ensureRelays();
    int relaysRunning();
    void stopRelays();
    QString pythonInfo();                         // python đang dùng (để báo lỗi)

    // máy
    struct State { QString code, text; };         // code: none busy relay_off lost error ok wait
    State deviceState(const QString &serial);
    QString traffic(const QString &serial);
    bool wanted(const QString &serial);
    QStringList wantedList();
    Outcome connect(const QString &serial, bool autoVpn, bool testAfter, const LogFn &step);
    Outcome quickRestore(const QString &serial);  // chỉ chạy lại adb reverse, chờ ≤10s app tự nối lại
    Outcome disconnect(const QString &serial);
    Outcome testNet(const QString &serial);
    QString connIssues(const QString &serial);   // kết nối app/game bị lỗi gần đây (relay ghi)
    QString model(const QString &serial);
    QStringList needReconnect(const QSet<QString> &online);

private:
    void load();
    void save();
    QString proxyBackupPath() const;           // proxy lưu riêng (usbnet_proxies_pw.json)
    void writeRelayCfg();
    int slot(const QString &serial);
    int shardOfSlot(int slot) { return slot / perRelay(); }
    QJsonObject readStatus(int shard);
    QJsonObject portStatus(const QString &serial);
    bool relayAlive(int shard);
    bool relayOurs(int shard);
    QString relayCfgPath() const;
    Outcome startRelay(int shard);
    Outcome waitOnline(const QString &serial, const LogFn &step, int tries = 3);
    Outcome installApp(const QString &serial, const LogFn &step);
    Outcome ensureApk(const LogFn &step);
    bool acceptVpnDialog(const QString &serial);
    QStringList pythonCmd();

    LogFn m_log;
    QRecursiveMutex m_mtx;
    QJsonObject m_state;
    QSet<QString> m_busy;
    QHash<QString, double> m_lostSince, m_lastTry;
    QHash<QString, QString> m_models;
    QHash<int, qint64> m_pids;                    // relay do PhoneWall bật: shard -> pid
    QHash<int, QPair<double, QJsonObject>> m_stCache;
    QMutex m_apkMtx;
    QMutex m_relayStartMtx;                       // nhiều máy cấp cùng lúc → chỉ 1 luồng được bật relay
};
