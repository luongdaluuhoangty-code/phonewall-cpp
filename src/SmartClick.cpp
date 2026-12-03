#include "SmartClick.h"
#include "Adb.h"

#include <QCoreApplication>
#include <QDateTime>
#include <QDir>
#include <QFile>
#include <QMutex>
#include <QRegularExpression>
#include <QThread>
#include <QXmlStreamReader>

using Tools::UiNode;

namespace {

struct Info {
    QString rid, text, desc, cls, inner;
    QString key() const { return rid + "\x1f" + text + "\x1f" + desc + "\x1f" + inner; }
};

QString attr(const UiNode &n, const char *k) { return n.a.value(QString::fromLatin1(k)).trimmed(); }

// chữ của các phần tử con (nút dạng khung: chữ nằm ở con, không nằm ở chính nút)
QString innerOf(const QList<UiNode> &nodes, int idx)
{
    const QRect box = nodes[idx].box;
    QStringList parts;
    for (int i = idx + 1; i < nodes.size() && parts.size() < 3; ++i) {
        if (!box.contains(nodes[i].box))
            continue;
        QString t = attr(nodes[i], "text");
        if (t.isEmpty())
            t = attr(nodes[i], "content-desc");
        if (!t.isEmpty() && !parts.contains(t))
            parts << t.left(60);
    }
    return parts.join('|');
}

Info infoOf(const QList<UiNode> &nodes, int idx)
{
    const UiNode &n = nodes[idx];
    return {attr(n, "resource-id"), attr(n, "text").left(80), attr(n, "content-desc").left(80), attr(n, "class"),
            innerOf(nodes, idx)};
}

bool actionable(const UiNode &n)
{
    return n.a.value("clickable") == "true" || n.a.value("long-clickable") == "true" || n.a.value("checkable") == "true";
}

} // namespace

namespace Smart {

QString Target::label() const
{
    QString s = !text.isEmpty() ? text : !desc.isEmpty() ? desc : !inner.isEmpty() ? inner.section('|', 0, 0)
                                                                                     : rid.section('/', -1);
    return s.left(30);
}

Screen read(const QString &serial)
{
    static const QRegularExpression boundsRe("\\[(-?\\d+),(-?\\d+)\\]\\[(-?\\d+),(-?\\d+)\\]");
    static const QRegularExpression overrideRe("Override size: (\\d+)x(\\d+)");
    static const QRegularExpression physRe("Physical size: (\\d+)x(\\d+)");
    Screen s;
    for (int attempt = 0; attempt < 2; ++attempt) {
        const QString out = Adb::shell(serial,
            "uiautomator dump /sdcard/pw_sc.xml >/dev/null 2>&1; "
            "echo \"IME=$(dumpsys input_method | grep -m1 -o 'mInputShown=[a-z]*')\"; wm size; cat /sdcard/pw_sc.xml",
            15000);
        const int a = out.indexOf("<hierarchy"), b = out.lastIndexOf("</hierarchy>");
        if (a < 0 || b <= a) {
            s.err = "không đọc được màn hình";
            QThread::msleep(300);
            continue;
        }
        QXmlStreamReader xml(out.mid(a, b - a + 12));
        QList<UiNode> nodes;
        QRect all;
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
                all |= n.box;
                nodes << n;
            }
        }
        if (xml.hasError() || nodes.isEmpty()) {
            s.err = "màn hình đang chuyển cảnh";
            QThread::msleep(300);
            continue;
        }
        QRegularExpressionMatch m = overrideRe.match(out);
        if (!m.hasMatch())
            m = physRe.match(out);
        QSize size = m.hasMatch() ? QSize(m.captured(1).toInt(), m.captured(2).toInt()) : all.size();
        if ((all.width() > all.height()) != (size.width() > size.height()))
            size.transpose();                           // máy đang xoay ngang
        s.ok = true;
        s.err.clear();
        s.nodes = nodes;
        s.size = size;
        s.ime = out.contains("mInputShown=true");
        return s;
    }
    return s;
}

Target describe(const Screen &s, double nx, double ny)
{
    Target t;
    if (!s.ok) {
        t.why = s.err;
        return t;
    }
    if (s.ime && ny > 0.5) {
        t.why = "đang bấm bàn phím";
        return t;
    }
    const QPoint p(int(nx * s.size.width()), int(ny * s.size.height()));
    int pick = -1;
    qint64 best = -1;
    for (int pass = 0; pass < 2 && pick < 0; ++pass) {   // ưu tiên phần tử bấm được, nhỏ nhất chứa điểm bấm
        for (int i = 0; i < s.nodes.size(); ++i) {
            const UiNode &n = s.nodes[i];
            if (!n.box.contains(p))
                continue;
            if (pass == 0 && !actionable(n))
                continue;
            if (pass == 1 && attr(n, "text").isEmpty() && attr(n, "content-desc").isEmpty() && attr(n, "resource-id").isEmpty())
                continue;
            const qint64 area = qint64(n.box.width()) * n.box.height();
            if (best < 0 || area < best) {
                best = area;
                pick = i;
            }
        }
    }
    if (pick < 0) {
        t.why = "chỗ bấm không phải nút";
        return t;
    }
    if (best > qint64(s.size.width()) * s.size.height() * 6 / 10) {
        t.why = "bấm vào vùng trống / khung lớn";
        return t;
    }
    const Info me = infoOf(s.nodes, pick);
    if (me.rid.isEmpty() && me.text.isEmpty() && me.desc.isEmpty() && me.inner.isEmpty()) {
        t.why = "nút không có tên";
        return t;
    }
    const QString key = me.key();
    t.sameCount = 0;
    for (int i = 0; i < s.nodes.size(); ++i)
        if (infoOf(s.nodes, i).key() == key) {
            if (i < pick)
                ++t.ordinal;
            ++t.sameCount;
        }
    t.found = true;
    t.rid = me.rid;
    t.text = me.text;
    t.desc = me.desc;
    t.cls = me.cls;
    t.inner = me.inner;
    const QPoint c = s.nodes[pick].box.center();
    t.nx = double(c.x()) / s.size.width();
    t.ny = double(c.y()) / s.size.height();
    return t;
}

std::optional<QPointF> locate(const Screen &s, const Target &t)
{
    if (!s.ok || !t.found || s.size.isEmpty())
        return std::nullopt;
    // "tên" của nút: chữ / mô tả / chữ bên trong (bản app hoặc Android khác nhau hay đổi mã nút
    // và hay dời chữ từ nút sang phần tử con → so theo tên là chính, mã nút chỉ để cộng thêm)
    auto nameOf = [](const Info &n) {
        return !n.text.isEmpty() ? n.text : !n.desc.isEmpty() ? n.desc : n.inner.section('|', 0, 0);
    };
    const Info want{t.rid, t.text, t.desc, t.cls, t.inner};
    const QString wantName = nameOf(want);
    QList<int> top;
    double topScore = 0;
    for (int i = 0; i < s.nodes.size(); ++i) {
        const Info n = infoOf(s.nodes, i);
        double sc = 0;
        bool ident = false;
        if (!wantName.isEmpty()) {
            const QString have = nameOf(n);
            if (have == wantName || n.text == wantName || n.desc == wantName) {
                sc += 4;
                ident = true;
                if (n.inner == t.inner)
                    sc += 0.5;
            } else if (!have.isEmpty()) {
                sc -= 3;                                // cùng mã nhưng khác chữ (vd dòng khác trong danh sách)
            }
        }
        if (!t.rid.isEmpty()) {
            if (n.rid == t.rid) {
                sc += wantName.isEmpty() ? 4 : 2;
                ident = ident || wantName.isEmpty();
            } else if (!n.rid.isEmpty()) {
                sc -= 0.5;
            }
        }
        if (n.cls == t.cls)
            sc += 1;
        if (actionable(s.nodes[i]))
            sc += 1;                                    // ưu tiên chính cái nút hơn chữ nằm trong nút
        if (!ident || sc < 3)
            continue;
        if (sc > topScore + 1e-9) {
            topScore = sc;
            top = {i};
        } else if (std::abs(sc - topScore) < 1e-9) {
            top << i;
        }
    }
    if (top.isEmpty())
        return std::nullopt;
    int pick = top.first();
    if (top.size() > 1) {
        if (top.size() == t.sameCount && t.ordinal < top.size()) {
            pick = top[t.ordinal];                      // cùng số nút giống nhau → lấy đúng thứ tự
        } else {                                        // khác số lượng → lấy nút gần vị trí cũ nhất
            double bestD = 1e18;
            for (int i : top) {
                const QPoint c = s.nodes[i].box.center();
                const double dx = double(c.x()) / s.size.width() - t.nx, dy = double(c.y()) / s.size.height() - t.ny;
                if (dx * dx + dy * dy < bestD) {
                    bestD = dx * dx + dy * dy;
                    pick = i;
                }
            }
        }
    }
    const QPoint c = s.nodes[pick].box.center();
    return QPointF(double(c.x()) / s.size.width(), double(c.y()) / s.size.height());
}

void saveDebug(const QString &serial, const QString &name, const Screen &s, const Target &t)
{
    static QMutex m;
    QMutexLocker l(&m);
    const QString dir = QCoreApplication::applicationDirPath() + "/logs";
    QDir().mkpath(dir);
    QFile f(dir + "/smartclick.txt");
    if (f.size() > 3 * 1024 * 1024)
        f.remove();
    if (!f.open(QIODevice::Append | QIODevice::Text))
        return;
    QString out = QString("\n===== %1  %2 (%3) không thấy nút\n").arg(QDateTime::currentDateTime().toString("yyyy-MM-dd HH:mm:ss"), name, serial);
    out += QString("CẦN TÌM: rid=%1 | text=%2 | desc=%3 | inner=%4 | class=%5\n").arg(t.rid, t.text, t.desc, t.inner, t.cls);
    out += QString("MÀN HÌNH MÁY NÀY (%1x%2, %3 phần tử):\n").arg(s.size.width()).arg(s.size.height()).arg(s.nodes.size());
    for (int i = 0; i < s.nodes.size(); ++i) {
        const Info n = infoOf(s.nodes, i);
        if (n.rid.isEmpty() && n.text.isEmpty() && n.desc.isEmpty())
            continue;
        out += QString("  %1%2 | rid=%3 | text=%4 | desc=%5\n").arg(actionable(s.nodes[i]) ? "[bấm] " : "")
                   .arg(n.cls.section('.', -1), n.rid, n.text, n.desc);
    }
    f.write(out.toUtf8());
}

} // namespace Smart
