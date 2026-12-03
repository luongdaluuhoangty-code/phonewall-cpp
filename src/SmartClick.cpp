#include "SmartClick.h"
#include "Adb.h"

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
    QList<int> top;
    double topScore = 0;
    for (int i = 0; i < s.nodes.size(); ++i) {
        const Info n = infoOf(s.nodes, i);
        double sc = 0;
        bool ident = false;
        auto cmp = [&](const QString &want, const QString &have, double plus, double minus) {
            if (want.isEmpty())
                return;
            if (have == want) {
                sc += plus;
                ident = true;
            } else if (!have.isEmpty()) {
                sc -= minus;
            }
        };
        cmp(t.rid, n.rid, 4, 2);
        cmp(t.text, n.text, 3, 3);
        cmp(t.desc, n.desc, 3, 3);
        cmp(t.inner, n.inner, 2, 1);
        if (n.cls == t.cls)
            sc += 1;
        if (actionable(s.nodes[i]))
            sc += 0.5;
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

} // namespace Smart
