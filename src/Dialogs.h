// Dialogs.h — cửa sổ "Mạng USB" và hộp "Điền proxy vào SocksDroid".
#pragma once
#include "Tools.h"

#include <QCheckBox>
#include <QDialog>
#include <QDoubleSpinBox>
#include <QHash>
#include <QLabel>
#include <QLineEdit>
#include <QSpinBox>
#include <QTableWidget>
#include <QWidget>

class MainWindow;
class UsbNet;
class Device;

class NetWindow : public QWidget
{
    Q_OBJECT
public:
    explicit NetWindow(MainWindow *w);
    void reload();
    void setCell(const QString &serial, int col, const QString &text, const QString &color = {});

    enum { C_STT, C_NAME, C_SERIAL, C_MODEL, C_NET, C_TEST, C_PROXY, C_IP, C_TRAFFIC, C_ACT, C_COUNT };

private:
    void refreshStatus();
    QStringList selected() const;
    void updateCount();
    void selectTicked();
    void saveOpts();
    void itemChanged(QTableWidgetItem *it);
    void batch(const QString &title, const QStringList &serials, std::function<Outcome(const QString &)> fn, int par = 0);
    Outcome connectJob(const QString &s);
    Outcome directJob(const QString &s);
    int markDuplicates();
    void removeDuplicates();
    void directSel(QStringList sel = {});
    Outcome checkJob(const QString &s);
    void connectSel();
    void disconnectSel(bool ask = true, QStringList sel = {});
    void testSel();
    void importProxy();
    void checkSel();
    void removeDead();
    void clearProxySel();
    void ctxMenu(const QPoint &pos);
    void showHelp();

    MainWindow *m_wall;
    UsbNet *m_net;
    QStringList m_serials;
    QHash<QString, QPair<bool, QString>> m_checks;
    bool m_filling = false;
    QLabel *m_relayLbl, *m_countLbl;
    QSpinBox *m_parallel, *m_perRelay;
    QDoubleSpinBox *m_delay;
    QCheckBox *m_autoVpn, *m_autoRe, *m_testAfter;
    QTableWidget *m_table;
};

class ProxyDialog : public QDialog
{
    Q_OBJECT
public:
    explicit ProxyDialog(MainWindow *w);
    QList<QPair<QString, Tools::Proxy>> plan() const;   // (serial, proxy) cho máy được tick & còn proxy
    int missingCount() const;
    bool autoStart() const { return m_autoStart->isChecked(); }
    bool pauseVideo() const { return m_pause->isChecked(); }
    int parallel() const { return m_par->value(); }
    bool deleteUsed() const { return m_delUsed->isChecked(); }
    QString filePath() const { return m_path->text(); }

private:
    void choose();
    void load(const QString &path);
    void assign();
    void checkAll(bool v);
    void checkFromWall();
    void ok();

    MainWindow *m_wall;
    QStringList m_serials;
    QList<Tools::Proxy> m_proxies;
    QLineEdit *m_path;
    QLabel *m_info;
    QSpinBox *m_start, *m_par;
    QTableWidget *m_table;
    QCheckBox *m_autoStart, *m_pause, *m_delUsed;
};
