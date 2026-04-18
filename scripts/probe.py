#!/usr/bin/env python3
"""
Insta360 GO Ultra - Protocol Probe

Connects to camera on port 6666, starts live stream,
and prints all packet types with sizes to stderr.
Useful for exploring unknown packet types.

Usage:
    python3 probe.py 2>&1 | less
"""
import socket
import struct
import sys
import time

CAMERA_IP = '192.168.42.1'
CAMERA_PORT = 6666

PKT_SYNC      = b'\x06\x00\x00syNceNdinS'
PKT_KEEPALIVE = b'\x05\x00\x00'

KNOWN_TYPES = {
    b'\x04\x00\x00': 'COMMAND/RESPONSE',
    b'\x05\x00\x00': 'KEEPALIVE',
    b'\x06\x00\x00': 'SYNC',
    b'\x01\x00\x00': 'VIDEO_DATA',
    b'\x09\x00\x00': 'UNKNOWN_09',
}


def pack_packet(payload: bytes) -> bytes:
    return struct.pack('<I', len(payload) + 4) + payload


def make_command(cmd_id: int, seq: int, proto: bytes = b'') -> bytes:
    return (
        b'\x04\x00\x00'
        + struct.pack('<H', cmd_id)
        + b'\x02'
        + struct.pack('<I', seq)[:3]
        + b'\x80\x00\x00'
        + proto
    )


def send(sock, payload):
    sock.sendall(pack_packet(payload))


def main():
    duration = int(sys.argv[1]) if len(sys.argv) > 1 else 10

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(10)
    sock.connect((CAMERA_IP, CAMERA_PORT))
    print(f'Connected. Probing for {duration}s...', file=sys.stderr)

    seq = [0]

    def cmd(cmd_id, proto=b''):
        send(sock, make_command(cmd_id, seq[0], proto))
        seq[0] += 1

    send(sock, PKT_SYNC)
    send(sock, PKT_KEEPALIVE)
    time.sleep(0.2)

    # StartLiveStream (cmd_id=1)
    cmd(1)

    buf = b''
    sock.settimeout(1)
    t_start = time.time()
    t_keep = time.time()
    type_counts: dict[str, int] = {}

    while time.time() - t_start < duration:
        if time.time() - t_keep > 2:
            try:
                send(sock, PKT_KEEPALIVE)
            except Exception:
                pass
            t_keep = time.time()

        try:
            buf += sock.recv(65536)
        except socket.timeout:
            continue

        while len(buf) >= 4:
            pkt_len = struct.unpack('<I', buf[:4])[0]
            if len(buf) < pkt_len:
                break

            pkt = buf[4:pkt_len]
            buf = buf[pkt_len:]

            if len(pkt) < 3:
                continue

            t = pkt[:3].hex()
            label = KNOWN_TYPES.get(pkt[:3], 'UNKNOWN')
            type_counts[t] = type_counts.get(t, 0) + 1

            if label not in ('VIDEO_DATA', 'KEEPALIVE'):
                print(f'[{label}] type={t} len={pkt_len} first_bytes={pkt[:24].hex()}',
                      file=sys.stderr)

    print('\n=== Summary ===', file=sys.stderr)
    for t, count in sorted(type_counts.items(), key=lambda x: -x[1]):
        label = KNOWN_TYPES.get(bytes.fromhex(t), 'UNKNOWN')
        print(f'  {t} ({label}): {count} packets', file=sys.stderr)


if __name__ == '__main__':
    main()
