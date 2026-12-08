#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
usbnet_relay.py — Relay cấp mạng cho điện thoại qua cáp USB, mỗi máy 1 proxy riêng.
===================================================================================
- Tương thích app gnirehtet (Genymobile, Apache 2.0) trên điện thoại: app tạo VPN, gửi gói IPv4
  qua `adb reverse localabstract:gnirehtet tcp:<cổng>` về PC; relay này nhận gói, mở kết nối thật
  ra Internet (trực tiếp hoặc qua proxy HTTP / SOCKS5 có user:pass) rồi trả gói về máy.
- Mỗi máy 1 cổng riêng trên PC → biết gói của máy nào → dùng proxy của máy đó.
- Chỉ dùng thư viện chuẩn Python (asyncio). Thường do PhoneWall tự bật, không cần chạy tay:

    python usbnet_relay.py --ports 31500-31524 --config usbnet_relay_config.json --status usbnet_status_0.json

File config (PhoneWall ghi, relay tự đọc lại khi đổi):
    {"ports": {"31500": {"type": "http", "host": "1.2.3.4", "port": 8080, "user": "u", "pass": "p"},
               "31501": null},
     "block_udp_with_proxy": true}
"""

import argparse
import asyncio
import base64
import json
import os
import random
import socket
import struct
import sys
import time

TCP, UDP = 6, 17
FIN, SYN, RST, PSH, ACK = 0x01, 0x02, 0x04, 0x08, 0x10
MAX_WINDOW = 0xFFFF
DEFAULT_MSS = 1400
CONNECT_TIMEOUT = 30            # gồm cả lần thử loại proxy thứ 2
HANDSHAKE_TIMEOUT = 6           # proxy im lặng khi chào hỏi = sai loại proxy
TCP_IDLE_TIMEOUT = 600          # kết nối không hoạt động 10 phút thì dọn
UDP_IDLE_TIMEOUT = 60
DNS_FALLBACK = ("1.1.1.1", "8.8.4.4")
_next_client_id = 1


# ---------------------------------------------------------------------------
# Checksum & dựng gói
# ---------------------------------------------------------------------------
def _csum(b):
    """Checksum Internet. Tính theo thứ tự byte của máy, ghi lại bằng '=H' → đúng trên mọi CPU."""
    if len(b) & 1:
        b = b + b"\0"
    s = sum(memoryview(b).cast("H"))
    while s >> 16:
        s = (s & 0xFFFF) + (s >> 16)
    return (~s) & 0xFFFF


def _ip_header(src, dst, proto, payload_len, ident):
    h = bytearray(struct.pack("!BBHHHBBH4s4s", 0x45, 0, 20 + payload_len, ident & 0xFFFF, 0x4000, 64,
                              proto, 0, src, dst))
    struct.pack_into("=H", h, 10, _csum(bytes(h)))
    return h


def tcp_packet(src, dst, sport, dport, seq, ack, flags, window, payload=b"", ident=0):
    tcp = bytearray(struct.pack("!HHIIBBHHH", sport, dport, seq & 0xFFFFFFFF, ack & 0xFFFFFFFF,
                                5 << 4, flags, window, 0, 0))
    tcp += payload
    pseudo = struct.pack("!4s4sBBH", src, dst, 0, TCP, len(tcp))
    struct.pack_into("=H", tcp, 16, _csum(pseudo + bytes(tcp)))
    return bytes(_ip_header(src, dst, TCP, len(tcp), ident) + tcp)


def udp_packet(src, dst, sport, dport, payload, ident=0):
    udp = bytearray(struct.pack("!HHHH", sport, dport, 8 + len(payload), 0)) + payload
    pseudo = struct.pack("!4s4sBBH", src, dst, 0, UDP, len(udp))
    c = _csum(pseudo + bytes(udp))
    struct.pack_into("=H", udp, 6, c or 0xFFFF)
    return bytes(_ip_header(src, dst, UDP, len(udp), ident) + udp)


def _ip_str(b):
    return socket.inet_ntoa(b)


def _parse_mss(opts):
    i = 0
    while i < len(opts):
        kind = opts[i]
        if kind == 0:
            break
        if kind == 1:
            i += 1
            continue
        if i + 1 >= len(opts):
            break
        ln = opts[i + 1]
        if kind == 2 and ln == 4 and i + 4 <= len(opts):
            return struct.unpack_from("!H", opts, i + 2)[0]
        if ln < 2:
            break
        i += ln
    return None


# ---------------------------------------------------------------------------
# Kết nối ra ngoài (trực tiếp / HTTP CONNECT / SOCKS5)
# ---------------------------------------------------------------------------
class ProxyError(Exception):
    def __init__(self, msg, switchable=False):
        super().__init__(msg)
        self.switchable = switchable          # True = có thể nhầm loại proxy (HTTP ↔ SOCKS5) → thử loại kia


async def _readexactly(reader, n):
    try:
        return await reader.readexactly(n)
    except (asyncio.IncompleteReadError, ConnectionError):
        raise ProxyError("proxy đóng kết nối", switchable=True)


async def open_upstream(host, port, proxy):
    """Trả về (reader, writer) đã nối tới host:port (qua proxy nếu có)."""
    if not proxy:
        return await asyncio.open_connection(host, port)
    try:
        reader, writer = await asyncio.open_connection(proxy["host"], int(proxy["port"]))
    except OSError as e:
        raise ProxyError(f"không kết nối được proxy ({e.__class__.__name__})")
    try:
        user, pw = proxy.get("user") or "", proxy.get("pass") or ""
        if proxy.get("type") == "socks5":
            writer.write(b"\x05\x02\x00\x02" if user else b"\x05\x01\x00")
            try:
                ver, method = await asyncio.wait_for(_readexactly(reader, 2), HANDSHAKE_TIMEOUT)
            except asyncio.TimeoutError:
                raise ProxyError("proxy không trả lời kiểu SOCKS5", switchable=True)
            if ver != 5:
                raise ProxyError("không phải proxy SOCKS5", switchable=True)
            if method == 2:
                if not user:
                    raise ProxyError("proxy SOCKS5 đòi user:pass")
                u, p = user.encode(), pw.encode()
                writer.write(b"\x01" + bytes([len(u)]) + u + bytes([len(p)]) + p)
                _, status = await _readexactly(reader, 2)
                if status != 0:
                    raise ProxyError("sai user:pass proxy")
            elif method != 0:
                raise ProxyError("proxy SOCKS5 không chấp nhận cách đăng nhập")
            try:
                addr = b"\x01" + socket.inet_aton(host)
            except OSError:
                hb = host.encode()
                addr = b"\x03" + bytes([len(hb)]) + hb
            writer.write(b"\x05\x01\x00" + addr + struct.pack("!H", port))
            ver, rep, _, atyp = await _readexactly(reader, 4)
            if rep != 0:
                msg = {1: "lỗi proxy", 2: "proxy chặn", 3: "mạng không tới được", 4: "máy đích không tới được",
                       5: "đích từ chối", 6: "hết thời gian", 7: "lệnh không hỗ trợ"}.get(rep, f"mã {rep}")
                raise ProxyError(f"SOCKS5: {msg}")
            n = {1: 4, 4: 16}.get(atyp)
            if n is None:
                n = (await _readexactly(reader, 1))[0]
            await _readexactly(reader, n + 2)
        elif proxy.get("type") == "socks4":   # SOCKS4a: không mật khẩu, user gửi làm userid
            writer.write(b"\x04\x01" + struct.pack("!H", port) + b"\x00\x00\x00\x01"
                         + user.encode() + b"\x00" + host.encode() + b"\x00")
            try:
                r = await asyncio.wait_for(_readexactly(reader, 8), HANDSHAKE_TIMEOUT)
            except asyncio.TimeoutError:
                raise ProxyError("proxy không trả lời kiểu SOCKS4", switchable=True)
            if r[0] != 0:
                raise ProxyError("không phải proxy SOCKS4", switchable=True)
            if r[1] != 0x5A:
                raise ProxyError(f"SOCKS4 từ chối (mã {r[1]})")
        else:  # HTTP CONNECT
            req = f"CONNECT {host}:{port} HTTP/1.1\r\nHost: {host}:{port}\r\n"
            if user:
                tok = base64.b64encode(f"{user}:{pw}".encode()).decode()
                req += f"Proxy-Authorization: Basic {tok}\r\n"
            req += "Proxy-Connection: keep-alive\r\n\r\n"
            writer.write(req.encode())
            try:
                head = await asyncio.wait_for(reader.readuntil(b"\r\n\r\n"), HANDSHAKE_TIMEOUT * 2)
            except asyncio.TimeoutError:
                raise ProxyError("proxy không trả lời kiểu HTTP", switchable=True)
            except (asyncio.IncompleteReadError, ConnectionError):
                raise ProxyError("proxy đóng kết nối", switchable=True)
            except asyncio.LimitOverrunError:
                raise ProxyError("proxy trả lời lạ", switchable=True)
            if not head.startswith(b"HTTP/"):
                raise ProxyError("không phải proxy HTTP", switchable=True)
            line = head.split(b"\r\n", 1)[0].decode("latin-1")
            parts = line.split()
            code = parts[1] if len(parts) > 1 else "?"
            if code == "407":
                raise ProxyError("sai user:pass proxy (407)")
            if code != "200":
                raise ProxyError(f"proxy từ chối ({line[:40]})")
        return reader, writer
    except Exception:
        writer.close()
        raise


# ---------------------------------------------------------------------------
# TCP (relay đóng vai "máy chủ" đối với điện thoại)
# ---------------------------------------------------------------------------
class TcpConn:
    def __init__(self, client, key, src, dst, sport, dport):
        self.client = client
        self.key = key
        self.src, self.dst = src, dst            # src = IP điện thoại (10.0.0.2), dst = IP đích
        self.sport, self.dport = sport, dport
        self.state = "connecting"
        self.rcv_nxt = 0
        self.iss = random.randint(0, 0xFFFFFFFF)
        self.snd_una = self.snd_nxt = self.iss
        self.snd_wnd = MAX_WINDOW
        self.mss = DEFAULT_MSS
        self.pending = bytearray()               # dữ liệu từ Internet chờ gửi xuống máy
        self.can_read = asyncio.Event()
        self.can_read.set()
        self.reader = self.writer = None
        self.up_eof = False
        self.fin_sent = False
        self.dev_fin = False
        self.last = time.time()
        self.adv_wnd = MAX_WINDOW
        self.task = None

    # --- gửi xuống máy ---
    def _window(self):
        buf = 0
        if self.writer and self.writer.transport:
            buf = self.writer.transport.get_write_buffer_size()
        return max(0, MAX_WINDOW - min(MAX_WINDOW, buf))

    def send_flags(self, flags, payload=b"", seq=None):
        self.adv_wnd = self._window()
        seq = self.snd_nxt if seq is None else seq
        self.client.send(tcp_packet(self.dst, self.src, self.dport, self.sport, seq, self.rcv_nxt,
                                    flags, self.adv_wnd, payload, self.client.next_ident()))

    def flush(self):
        while self.pending:
            in_flight = (self.snd_nxt - self.snd_una) & 0xFFFFFFFF
            room = self.snd_wnd - in_flight
            if room <= 0:
                break
            n = min(self.mss, room, len(self.pending))
            chunk = bytes(self.pending[:n])
            del self.pending[:n]
            self.send_flags(ACK | PSH, chunk)
            self.snd_nxt = (self.snd_nxt + n) & 0xFFFFFFFF
            self.client.stats["down"] += n
        if len(self.pending) < 4 * MAX_WINDOW:
            self.can_read.set()
        else:
            self.can_read.clear()
        if self.up_eof and not self.pending and not self.fin_sent and self.state == "established":
            self.send_flags(FIN | ACK)
            self.snd_nxt = (self.snd_nxt + 1) & 0xFFFFFFFF
            self.fin_sent = True
        self._maybe_done()

    def _maybe_done(self):
        if self.fin_sent and self.dev_fin and self.snd_una == self.snd_nxt:
            self.close(rst=False)

    def close(self, rst=False):
        if self.state == "closed":
            return
        if rst:
            self.send_flags(RST | ACK)
        self.state = "closed"
        self.client.tcp.pop(self.key, None)
        if self.writer:
            try:
                self.writer.close()
            except Exception:
                pass
        if self.task and not self.task.done() and self.task is not asyncio.current_task():
            self.task.cancel()

    # --- kết nối ra ngoài ---
    async def start(self):
        host = _ip_str(self.dst)
        proxy = self.client.relay.proxy_for(self.client.port)
        try:
            self.reader, self.writer = await asyncio.wait_for(
                self.client.relay.connect_via(host, self.dport, proxy), CONNECT_TIMEOUT)
        except (ProxyError, OSError, asyncio.TimeoutError) as e:
            msg = str(e) if isinstance(e, ProxyError) else (
                "hết thời gian kết nối" if isinstance(e, asyncio.TimeoutError) else f"lỗi mạng ({e.__class__.__name__})")
            self.client.relay.note_fail(self.client.port, f"{host}:{self.dport}", msg)
            if isinstance(e, ProxyError) or proxy:
                self.client.relay.note_error(self.client.port, msg)
            if self.state != "closed":
                self.close(rst=True)
            return
        if self.state == "closed":
            self.writer.close()
            return
        self.client.relay.note_ok(self.client.port, self.dport)
        self.state = "syn_ack_sent"
        self.send_flags(SYN | ACK)
        self.snd_nxt = (self.snd_nxt + 1) & 0xFFFFFFFF
        self.task = asyncio.ensure_future(self._pump())

    async def _pump(self):
        try:
            while self.state != "closed":
                await self.can_read.wait()
                data = await self.reader.read(65536)
                self.last = time.time()
                if not data:
                    self.up_eof = True
                    self.flush()
                    return
                self.pending += data
                self.flush()
        except (OSError, ConnectionError):
            if self.state != "closed":
                self.close(rst=True)
        except asyncio.CancelledError:
            pass

    async def _drain_and_update(self):
        try:
            await self.writer.drain()
        except Exception:
            return
        if self.state not in ("closed",) and self.adv_wnd < MAX_WINDOW // 2:
            self.send_flags(ACK)                 # báo cửa sổ đã rộng lại

    # --- nhận gói từ máy ---
    def on_packet(self, flags, seq, ack, window, payload):
        self.last = time.time()
        if flags & RST:
            self.close(rst=False)
            return
        if self.state == "connecting":
            return                                # đang mở kết nối ra ngoài, bỏ qua SYN gửi lại
        if flags & SYN and not flags & ACK:
            if self.state == "syn_ack_sent":      # máy hỏi lại → gửi lại SYN-ACK
                self.send_flags(SYN | ACK, seq=self.iss)
            return
        if flags & ACK:
            d = (ack - self.snd_una) & 0xFFFFFFFF
            if 0 < d <= ((self.snd_nxt - self.snd_una) & 0xFFFFFFFF):
                self.snd_una = ack
            self.snd_wnd = window
            if self.state == "syn_ack_sent" and self.snd_una == self.snd_nxt:
                self.state = "established"
        if self.state == "syn_ack_sent":
            return
        if payload:
            off = (self.rcv_nxt - seq) & 0xFFFFFFFF
            if off < len(payload):                # có phần dữ liệu mới
                data = payload[off:]
                if self.writer and not self.dev_fin:
                    self.writer.write(data)
                    self.client.stats["up"] += len(data)
                    asyncio.ensure_future(self._drain_and_update())
                self.rcv_nxt = (self.rcv_nxt + len(data)) & 0xFFFFFFFF
                if flags & FIN:
                    self._on_fin()
                self.send_flags(ACK)
            elif ((seq - self.rcv_nxt) & 0xFFFFFFFF) < 0x80000000 and seq != self.rcv_nxt:
                self.send_flags(ACK)              # gói đến sớm (hiếm) → nhắc lại ACK
            else:
                self.send_flags(ACK)              # gói trùng
        elif flags & FIN and seq == self.rcv_nxt and not self.dev_fin:
            self._on_fin()
            self.send_flags(ACK)
        self.flush()

    def _on_fin(self):
        self.dev_fin = True
        self.rcv_nxt = (self.rcv_nxt + 1) & 0xFFFFFFFF
        if self.writer and self.writer.can_write_eof():
            try:
                self.writer.write_eof()
            except OSError:
                pass


# ---------------------------------------------------------------------------
# UDP / DNS
# ---------------------------------------------------------------------------
class _UdpProto(asyncio.DatagramProtocol):
    def __init__(self, conn):
        self.conn = conn

    def datagram_received(self, data, addr):
        self.conn.on_reply(data)

    def error_received(self, exc):
        pass


class UdpConn:
    def __init__(self, client, key, src, dst, sport, dport):
        self.client, self.key = client, key
        self.src, self.dst, self.sport, self.dport = src, dst, sport, dport
        self.transport = None
        self.last = time.time()
        self.queue = []

    async def start(self, payload):
        self.queue.append(payload)
        loop = asyncio.get_running_loop()
        try:
            self.transport, _ = await loop.create_datagram_endpoint(
                lambda: _UdpProto(self), remote_addr=(_ip_str(self.dst), self.dport))
        except OSError:
            self.client.udp.pop(self.key, None)
            return
        for p in self.queue:
            self.transport.sendto(p)
        self.queue = []

    def send(self, payload):
        self.last = time.time()
        if self.transport:
            self.transport.sendto(payload)
        else:
            self.queue.append(payload)

    def on_reply(self, data):
        self.last = time.time()
        self.client.stats["down"] += len(data)
        self.client.send(udp_packet(self.dst, self.src, self.dport, self.sport, data, self.client.next_ident()))

    def close(self):
        if self.transport:
            self.transport.close()
        self.client.udp.pop(self.key, None)


async def _dns_query(server, payload, timeout=2.5):
    loop = asyncio.get_running_loop()
    fut = loop.create_future()

    class P(asyncio.DatagramProtocol):
        def datagram_received(self, data, addr):
            if not fut.done():
                fut.set_result(data)

        def error_received(self, exc):
            if not fut.done():
                fut.set_exception(exc)
    tr, _ = await loop.create_datagram_endpoint(P, remote_addr=(server, 53))
    try:
        tr.sendto(payload)
        return await asyncio.wait_for(fut, timeout)
    finally:
        tr.close()


# ---------------------------------------------------------------------------
# 1 điện thoại = 1 Client
# ---------------------------------------------------------------------------
class Client:
    def __init__(self, relay, port, reader, writer):
        global _next_client_id
        self.relay, self.port = relay, port
        self.reader, self.writer = reader, writer
        self.id = _next_client_id
        _next_client_id += 1
        self.tcp, self.udp = {}, {}
        self.ident = random.randint(0, 0xFFFF)
        self.stats = relay.port_stats(port)

    def next_ident(self):
        self.ident = (self.ident + 1) & 0xFFFF
        return self.ident

    def send(self, pkt):
        if not self.writer.is_closing():
            self.writer.write(pkt)

    async def run(self):
        self.writer.write(struct.pack("!i", self.id))          # gnirehtet: gửi client id trước
        buf = bytearray()
        try:
            while True:
                data = await self.reader.read(1 << 17)
                if not data:
                    break
                buf += data
                while len(buf) >= 20:
                    ver = buf[0] >> 4
                    if ver == 4:
                        total = (buf[2] << 8) | buf[3]
                    elif ver == 6 and len(buf) >= 40:
                        total = 40 + ((buf[4] << 8) | buf[5])
                    else:
                        if ver != 6:
                            raise ConnectionError("gói lạ")
                        break
                    if total < 20:
                        raise ConnectionError("gói lỗi")
                    if len(buf) < total:
                        break
                    pkt = bytes(buf[:total])
                    del buf[:total]
                    if ver == 4:
                        self.handle(pkt)
                if self.writer.transport.get_write_buffer_size() > 4 << 20:
                    await self.writer.drain()
        except (ConnectionError, OSError):
            pass
        finally:
            for c in list(self.tcp.values()):
                c.close(rst=False)
            for u in list(self.udp.values()):
                u.close()
            try:
                self.writer.close()
            except Exception:
                pass

    def handle(self, pkt):
        ihl = (pkt[0] & 0x0F) * 4
        proto = pkt[9]
        src, dst = pkt[12:16], pkt[16:20]
        if proto == TCP and len(pkt) >= ihl + 20:
            sport, dport, seq, ack, offflags, window = struct.unpack_from("!HHIIHH", pkt, ihl)
            doff = (offflags >> 12) * 4
            flags = offflags & 0x3F
            payload = pkt[ihl + doff:]
            key = (src, sport, dst, dport)
            conn = self.tcp.get(key)
            if conn is None:
                if flags & SYN and not flags & ACK:
                    conn = TcpConn(self, key, src, dst, sport, dport)
                    conn.rcv_nxt = (seq + 1) & 0xFFFFFFFF
                    conn.snd_wnd = window
                    conn.mss = min(_parse_mss(pkt[ihl + 20:ihl + doff]) or DEFAULT_MSS, 16000)
                    self.tcp[key] = conn
                    asyncio.ensure_future(conn.start())
                elif not flags & RST:            # gói của kết nối đã mất → bảo máy đóng
                    self.send(tcp_packet(dst, src, dport, sport, ack, (seq + len(payload)) & 0xFFFFFFFF,
                                         RST | ACK, 0, b"", self.next_ident()))
                return
            conn.on_packet(flags, seq, ack, window, payload)
        elif proto == UDP and len(pkt) >= ihl + 8:
            sport, dport, ulen = struct.unpack_from("!HHH", pkt, ihl)
            payload = pkt[ihl + 8:ihl + ulen] if ulen >= 8 else pkt[ihl + 8:]
            self.stats["up"] += len(payload)
            if dport == 53:
                asyncio.ensure_future(self._dns(src, dst, sport, payload))
                return
            proxy = self.relay.proxy_for(self.port)
            if dport == 443 or (proxy and self.relay.block_udp_with_proxy):
                if dport != 443:                  # ghi lại: game dùng UDP mà bị chặn → biết lý do không vào được
                    self.relay.note_udp_blocked(self.port, f"{_ip_str(dst)}:{dport}")
                return                            # chặn QUIC / UDP khi có proxy → app tự dùng TCP qua proxy
            key = (src, sport, dst, dport)
            u = self.udp.get(key)
            if u is None:
                u = UdpConn(self, key, src, dst, sport, dport)
                self.udp[key] = u
                asyncio.ensure_future(u.start(payload))
            else:
                u.send(payload)
        # ICMP / khác: bỏ qua (gnirehtet không hỗ trợ ping ICMP)

    async def _dns(self, src, dst, sport, payload):
        servers = [_ip_str(dst)] + [s for s in DNS_FALLBACK if s != _ip_str(dst)]
        for s in servers:
            try:
                data = await _dns_query(s, payload)
            except (OSError, asyncio.TimeoutError):
                continue
            self.stats["down"] += len(data)
            self.stats["dns_ok"] = time.time()
            self.send(udp_packet(dst, src, 53, sport, data, self.next_ident()))
            return
        self.relay.note_error(self.port, "DNS không trả lời (PC có mạng không?)")

    def reset_all_tcp(self):
        """Đổi proxy → cắt các kết nối cũ để app mở lại qua proxy mới."""
        for c in list(self.tcp.values()):
            c.close(rst=True)

    def cleanup_idle(self, now):
        for c in list(self.tcp.values()):
            if now - c.last > TCP_IDLE_TIMEOUT:
                c.close(rst=True)
        for u in list(self.udp.values()):
            if now - u.last > UDP_IDLE_TIMEOUT:
                u.close()


# ---------------------------------------------------------------------------
# Relay (nhiều cổng = nhiều máy)
# ---------------------------------------------------------------------------
class Relay:
    def __init__(self, ports, config_path, status_path):
        self.ports = ports
        self.config_path, self.status_path = config_path, status_path
        self.proxies = {}
        self.block_udp_with_proxy = True
        self.clients = {}           # port -> Client
        self.stats = {}
        self.listen_err = {}
        self.learned = {}           # (host, port proxy) -> "http" | "socks5" đã nhận ra
        self.fails = {}             # port -> {"ip:cổng": [số lần, lỗi, lúc]}  kết nối TCP của app bị lỗi
        self.udp_blocked = {}       # port -> {"ip:cổng": [số gói, lúc]}       UDP bị chặn vì có proxy
        self.ok_ports = {}          # port -> {cổng đích: lúc}                 cổng đích đã nối được
        self._cfg_mtime = None

    async def connect_via(self, host, port, proxy):
        """Như _connect_via_once; proxy báo lỗi tạm (502/503/504 — proxy chưa tới được đích) → thử lại tối đa 2 lần."""
        for attempt in range(3):
            try:
                return await self._connect_via_once(host, port, proxy)
            except ProxyError as e:
                if attempt < 2 and any(c in str(e) for c in (" 502", " 503", " 504")):
                    await asyncio.sleep(0.5 + attempt)
                    continue
                raise

    async def _connect_via_once(self, host, port, proxy):
        """Kết nối qua proxy; tự nhận proxy là HTTP hay SOCKS5 (nhớ lại cho lần sau)."""
        if not proxy:
            return await open_upstream(host, port, None)
        key = (proxy["host"], int(proxy["port"]))
        first = self.learned.get(key, proxy.get("type") or "http")
        err = None
        for t in [first] + [x for x in ("http", "socks5", "socks4") if x != first]:
            try:
                rw = await open_upstream(host, port, dict(proxy, type=t))
                self.learned[key] = t
                return rw
            except ProxyError as e:
                if err is None:
                    err = e
                if not e.switchable:
                    raise
        # thử cả HTTP lẫn SOCKS5 đều bị ngắt → gần như chắc chắn proxy chết / chưa whitelist IP PC
        raise ProxyError(f"{err} (đã thử HTTP, SOCKS5, SOCKS4) — proxy chết, hết hạn hoặc chưa whitelist IP của PC")

    def port_stats(self, port):
        return self.stats.setdefault(port, {"up": 0, "down": 0, "last_ok": 0, "last_err": 0, "err": "",
                                            "since": 0, "dns_ok": 0})

    def proxy_for(self, port):
        return self.proxies.get(port)

    def note_ok(self, port, dport=None):
        now = time.time()
        self.port_stats(port)["last_ok"] = now
        if dport is not None:
            self.ok_ports.setdefault(port, {})[dport] = now

    def note_fail(self, port, dest, msg):
        d = self.fails.setdefault(port, {})
        n = d.get(dest, [0])[0] + 1
        d[dest] = [n, msg, time.time()]
        if len(d) > 40:                          # giữ 40 đích gần nhất
            for k in sorted(d, key=lambda k: d[k][2])[:len(d) - 40]:
                del d[k]

    def note_udp_blocked(self, port, dest):
        d = self.udp_blocked.setdefault(port, {})
        n = d.get(dest, [0])[0] + 1
        d[dest] = [n, time.time()]
        if len(d) > 40:
            for k in sorted(d, key=lambda k: d[k][1])[:len(d) - 40]:
                del d[k]

    def recent_issues(self, port, now, window=600):
        fails = sorted(([k, v[0], v[1], int(now - v[2])] for k, v in self.fails.get(port, {}).items()
                        if now - v[2] < window), key=lambda x: x[3])[:10]
        udp = sorted(([k, v[0], int(now - v[1])] for k, v in self.udp_blocked.get(port, {}).items()
                      if now - v[1] < window), key=lambda x: x[2])[:10]
        okp = sorted(int(k) for k, t in self.ok_ports.get(port, {}).items() if now - t < window)
        return fails, udp, okp

    def note_error(self, port, msg):
        st = self.port_stats(port)
        st["last_err"], st["err"] = time.time(), msg

    def load_config(self):
        try:
            mt = os.path.getmtime(self.config_path)
        except OSError:
            return
        if mt == self._cfg_mtime:
            return
        self._cfg_mtime = mt
        try:
            with open(self.config_path, encoding="utf-8") as f:
                cfg = json.load(f)
        except (OSError, ValueError):
            self._cfg_mtime = None                 # đang ghi dở → đọc lại lần sau
            return
        new = {}
        for k, v in (cfg.get("ports") or {}).items():
            try:
                p = int(k)
            except ValueError:
                continue
            if p in self.ports and v and v.get("host"):
                new[p] = v
        self.block_udp_with_proxy = bool(cfg.get("block_udp_with_proxy", True))
        for p in self.ports:
            if self.proxies.get(p) != new.get(p) and p in self.clients:
                self.clients[p].reset_all_tcp()
                st = self.port_stats(p)
                st["last_ok"], st["last_err"], st["err"] = 0, 0, ""
        self.proxies = new

    def _ptype(self, p):
        px = self.proxies.get(p)
        if not px:
            return ""
        return self.learned.get((px["host"], int(px["port"])), "")

    def write_status(self):
        now = time.time()
        ports = {}
        for p in self.ports:
            st = self.port_stats(p)
            c = self.clients.get(p)
            fails, udp, okp = self.recent_issues(p, now)
            ports[str(p)] = dict(st, connected=bool(c), conns=len(c.tcp) if c else 0,
                                 fails=fails, udp_blocked=udp, ok_ports=okp,
                                 listening=p not in self.listen_err, listen_err=self.listen_err.get(p, ""),
                                 proxy=bool(self.proxies.get(p)),
                                 ptype=self._ptype(p))
        data = {"pid": os.getpid(), "time": now, "config": self.config_path, "ports": ports}
        tmp = f"{self.status_path}.tmp"
        try:
            with open(tmp, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except OSError:
            return
        # Windows: PhoneWall đang đọc file → os.replace bị từ chối. Thử lại vài lần, cuối cùng ghi thẳng.
        for _ in range(5):
            try:
                os.replace(tmp, self.status_path)
                return
            except OSError:
                time.sleep(0.03)
        try:
            with open(self.status_path, "w", encoding="utf-8") as f:
                json.dump(data, f)
        except OSError:
            pass

    async def _handle(self, port, reader, writer):
        old = self.clients.get(port)
        if old:                                   # máy kết nối lại → bỏ phiên cũ
            try:
                old.writer.close()
            except Exception:
                pass
        sock = writer.get_extra_info("socket")
        if sock:
            try:
                sock.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            except OSError:
                pass
        c = Client(self, port, reader, writer)
        self.clients[port] = c
        st = self.port_stats(port)
        st["since"] = time.time()
        try:
            await c.run()
        finally:
            if self.clients.get(port) is c:
                del self.clients[port]
                st["since"] = 0

    async def main(self):
        self.load_config()
        servers = []
        for p in self.ports:
            try:
                srv = await asyncio.start_server(lambda r, w, p=p: self._handle(p, r, w), "127.0.0.1", p)
                servers.append(srv)
            except OSError as e:
                self.listen_err[p] = f"cổng {p} đang bị chương trình khác dùng ({e.__class__.__name__})"
        if self.listen_err:
            # cổng đã bị relay khác giữ → KHÔNG chạy nửa vời (2 relay chia nhau cổng = máy lúc có lúc mất mạng)
            for srv in servers:
                srv.close()
            busy = ", ".join(str(p) for p in sorted(self.listen_err))
            print(f"[relay] thoát: cổng {busy} đang bị chương trình khác giữ", file=sys.stderr, flush=True)
            return
        print(f"[relay] nghe {len(servers)} cổng {self.ports[0]}-{self.ports[-1]}", flush=True)
        tick = 0
        while True:
            await asyncio.sleep(1)
            tick += 1
            if tick % 2 == 0:
                self.load_config()
            if tick % 15 == 0:
                now = time.time()
                for c in list(self.clients.values()):
                    c.cleanup_idle(now)
            self.write_status()


def parse_ports(s):
    out = []
    for part in s.split(","):
        part = part.strip()
        if "-" in part:
            a, b = part.split("-", 1)
            out.extend(range(int(a), int(b) + 1))
        elif part:
            out.append(int(part))
    return sorted(set(out))


def main():
    ap = argparse.ArgumentParser(description="Relay mạng USB có proxy riêng từng máy (tương thích gnirehtet)")
    ap.add_argument("--ports", required=True, help="vd 31500-31524")
    ap.add_argument("--config", default="usbnet_relay_config.json")
    ap.add_argument("--status", default="usbnet_status.json")
    a = ap.parse_args()
    relay = Relay(parse_ports(a.ports), a.config, a.status)
    try:
        asyncio.run(relay.main())
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
