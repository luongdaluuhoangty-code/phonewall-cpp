// SmartClick.h — "Click theo nút": bấm trên máy chính → tìm đúng nút đó trên từng máy khác rồi bấm vào giữa nút.
//   Không phụ thuộc toạ độ → khác bản app / khác Android / khác vị trí cuộn vẫn bấm trúng.
//   Chỗ không có nút (ảnh, game, bàn phím, thanh điều hướng) → trả về "không thấy" để click theo toạ độ.
#pragma once
#include "Tools.h"

#include <QList>
#include <QPointF>
#include <QSize>
#include <QString>

#include <optional>

namespace Smart {

using Tools::UiNode;

struct Screen {
    bool ok = false;
    QString err;
    QList<UiNode> nodes;
    QSize size;          // cỡ màn hình thật theo chiều đang xoay
    bool ime = false;    // bàn phím đang hiện
};

struct Target {
    bool found = false;
    QString why;         // lý do không dùng được (để ghi log)
    QString rid, text, desc, cls, inner;
    int ordinal = 0;     // thứ tự trong các nút giống hệt nhau trên máy chính
    int sameCount = 1;   // máy chính có bao nhiêu nút giống hệt
    double nx = 0, ny = 0;
    QString label() const;
};

Screen read(const QString &serial);                          // ~1-2 giây
Target describe(const Screen &s, double nx, double ny);      // nút ở chỗ bấm trên máy chính
std::optional<QPointF> locate(const Screen &s, const Target &t);   // giữa nút trên máy khác (toạ độ 0..1)
void saveDebug(const QString &serial, const QString &name, const Screen &s, const Target &t);  // logs/smartclick.txt

} // namespace Smart
