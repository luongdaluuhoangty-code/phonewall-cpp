// Store.h — tên máy dùng chung (device_names.json, chung với toolclick / Coord / bản Python)
//           và nhóm máy (groups.json cạnh PhoneWall.exe, cùng định dạng bản Python).
#pragma once
#include <QList>
#include <QPair>
#include <QString>
#include <QStringList>

namespace Names {
QString file();                                        // %USERPROFILE%/toolclick_shared/device_names.json
QString get(const QString &serial);
void set(const QString &serial, const QString &name);  // rỗng = xoá tên
QString findDuplicate(const QString &name, const QString &exceptSerial);
bool changedSinceLastCheck();                          // tool khác vừa đổi tên?
} // namespace Names

namespace Groups {
using List = QList<QPair<QString, QStringList>>;       // giữ thứ tự nhóm
List load();
void save(const List &groups);
} // namespace Groups
