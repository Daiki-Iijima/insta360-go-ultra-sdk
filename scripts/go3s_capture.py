#!/usr/bin/env python3
"""Diagnostic v2: dump raw GO 3S TCP stream + extracted ES for offline analysis.

Usage (on camera WiFi):
    python3 scripts/go3s_capture.py 10
Writes:
    /tmp/go3s_raw.bin   - exact raw bytes received on the socket
    /tmp/go3s_es.h264   - extracted ES (sub-type 0x20 packets, offset 12)
    /tmp/go3s_log.txt   - packet summary log
"""
import socket
import struct
import sys
import time

CAMERA_IP = '192.168.42.1'
CAMERA_PORT = 6666
PKT_SYNC = b'\x06\x00\x00syNceNdinS'
PKT_KEEPALIVE = b'\x05\x00\x00'
START_STREAM_PROTO = bytes.fromhex('10013028381d4001482850225801')


def pack_packet(p):
    return struct.pack('<I', len(p) + 4) + p


def make_command(cmd_id, seq, proto=b''):
    return (b'\x04\x00\x00' + struct.pack('<H', cmd_id) + b'\x02'
            + struct.pack('<I', seq)[:3] + b'\x80\x00\x00' + proto)


def main():
    duration = float(sys.argv[1]) if len(sys.argv) > 1 else 10
    raw_f = open('/tmp/go3s_raw.bin', 'wb')
    es_f = open('/tmp/go3s_es.h264', 'wb')
    log_f = open('/tmp/go3s_log.txt', 'w')

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(10)
    sock.connect((CAMERA_IP, CAMERA_PORT))
    print('connected', file=sys.stderr)

    sock.sendall(pack_packet(PKT_SYNC))
    sock.sendall(pack_packet(PKT_KEEPALIVE))
    time.sleep(0.2)
    sock.sendall(pack_packet(make_command(1, 0, START_STREAM_PROTO)))

    buf = b''
    sock.settimeout(2)
    t0 = time.time()
    t_keep = time.time()
    n = {}
    while time.time() - t0 < duration:
        if time.time() - t_keep > 2:
            try:
                sock.sendall(pack_packet(PKT_KEEPALIVE))
            except Exception:
                pass
            t_keep = time.time()
        try:
            chunk = sock.recv(131072)
        except socket.timeout:
            continue
        if not chunk:
            break
        raw_f.write(chunk)
        buf += chunk
        while len(buf) >= 4:
            pkt_len = struct.unpack('<I', buf[:4])[0]
            if len(buf) < pkt_len:
                break
            pkt = buf[4:pkt_len]
            buf = buf[pkt_len:]
            if len(pkt) < 4:
                continue
            key = pkt[:4].hex()
            n[key] = n.get(key, 0) + 1
            if pkt[:3] == b'\x01\x00\x00' and pkt[3] == 0x20:
                es_f.write(pkt[12:])
                log_f.write(f'VID20 len={len(pkt)} head={pkt[:20].hex(" ")}\n')
            elif pkt[:3] == b'\x04\x00\x00':
                log_f.write(f'RESP len={len(pkt)} full={pkt.hex(" ")}\n')

    for key, cnt in sorted(n.items()):
        log_f.write(f'count {key}: {cnt}\n')
        print(f'count {key}: {cnt}', file=sys.stderr)
    raw_f.close(); es_f.close(); log_f.close()
    print('wrote /tmp/go3s_raw.bin /tmp/go3s_es.h264 /tmp/go3s_log.txt', file=sys.stderr)


if __name__ == '__main__':
    main()
