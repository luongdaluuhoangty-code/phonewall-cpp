// Net.h — socket TCP tối giản (Windows/Linux), dùng cho kết nối video/điều khiển tới scrcpy-server.
#pragma once
#include <cstring>

#ifdef _WIN32
#ifndef WIN32_LEAN_AND_MEAN
#define WIN32_LEAN_AND_MEAN
#endif
#ifndef NOMINMAX
#define NOMINMAX
#endif
#include <winsock2.h>
#include <ws2tcpip.h>
using sock_t = SOCKET;
static const sock_t SOCK_INVALID = INVALID_SOCKET;
#else
#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <sys/time.h>
#include <unistd.h>
using sock_t = int;
static const sock_t SOCK_INVALID = -1;
#endif

namespace Net {

inline void init()
{
#ifdef _WIN32
    WSADATA d;
    WSAStartup(MAKEWORD(2, 2), &d);
#endif
}

inline void closeSock(sock_t s)
{
    if (s == SOCK_INVALID)
        return;
#ifdef _WIN32
    closesocket(s);
#else
    ::close(s);
#endif
}

// Đóng từ luồng khác: shutdown làm recv/send đang chờ ở luồng kia trả lỗi ngay.
inline void shutdownSock(sock_t s)
{
    if (s == SOCK_INVALID)
        return;
#ifdef _WIN32
    shutdown(s, SD_BOTH);
#else
    shutdown(s, SHUT_RDWR);
#endif
}

inline void setRecvTimeout(sock_t s, int ms)
{
#ifdef _WIN32
    DWORD t = ms;
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, reinterpret_cast<const char *>(&t), sizeof(t));
#else
    timeval tv{ms / 1000, (ms % 1000) * 1000};
    setsockopt(s, SOL_SOCKET, SO_RCVTIMEO, &tv, sizeof(tv));
#endif
}

inline sock_t connectLocal(int port)
{
    sock_t s = socket(AF_INET, SOCK_STREAM, IPPROTO_TCP);
    if (s == SOCK_INVALID)
        return SOCK_INVALID;
    sockaddr_in a{};
    a.sin_family = AF_INET;
    a.sin_port = htons(static_cast<unsigned short>(port));
    a.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
    if (::connect(s, reinterpret_cast<sockaddr *>(&a), sizeof(a)) != 0) {
        closeSock(s);
        return SOCK_INVALID;
    }
    int one = 1;
    setsockopt(s, IPPROTO_TCP, TCP_NODELAY, reinterpret_cast<const char *>(&one), sizeof(one));
    return s;
}

inline bool recvAll(sock_t s, char *buf, int n)
{
    int got = 0;
    while (got < n) {
        int r = recv(s, buf + got, n - got, 0);
        if (r <= 0)
            return false;
        got += r;
    }
    return true;
}

inline bool sendAll(sock_t s, const char *buf, int n)
{
    int sent = 0;
    while (sent < n) {
        int r = send(s, buf + sent, n - sent, 0);
        if (r <= 0)
            return false;
        sent += r;
    }
    return true;
}

// Cổng có adb server đang nghe không (hỏi host:version, chờ tối đa 600ms; không tự bật server mới).
// Chỉ kết nối thôi chưa đủ: cổng có thể bị chương trình khác chiếm (vd. svchost ở 5040) → treo.
inline bool portOpen(int port)
{
    sock_t s = connectLocal(port);
    if (s == SOCK_INVALID)
        return false;
    setRecvTimeout(s, 600);
    const char req[] = "000chost:version";
    bool ok = false;
    if (sendAll(s, req, 16)) {
        char buf[4];
        ok = recvAll(s, buf, 4) && std::memcmp(buf, "OKAY", 4) == 0;
    }
    closeSock(s);
    return ok;
}

// Cổng có đúng là adb server không? (Windows có dịch vụ CDPSvc chiếm cổng 5040 → không phải adb)
inline bool isAdbServer(int port)
{
    sock_t s = connectLocal(port);
    if (s == SOCK_INVALID)
        return false;
    setRecvTimeout(s, 800);
    const char req[] = "000chost:version";
    bool ok = false;
    if (sendAll(s, req, 16)) {
        char buf[4];
        ok = recvAll(s, buf, 4) && memcmp(buf, "OKAY", 4) == 0;
    }
    closeSock(s);
    return ok;
}

} // namespace Net
