#!/usr/bin/env python3
"""
Insta360 GO Ultra - Live Stream to stdout (H.265 Annex B)

Usage (Mac):
    ssh pi@<RPi_IP> 'python3 stream.py' | ffplay -f hevc -i pipe:0

    # With lower latency:
    ssh pi@<RPi_IP> 'python3 stream.py' | ffplay -f hevc -fflags nobuffer -flags low_delay -i pipe:0
"""
import socket
import struct
import sys
import time

CAMERA_IP = '192.168.42.1'
CAMERA_PORT = 6666

# Protocol constants
PKT_SYNC      = b'\x06\x00\x00syNceNdinS'
PKT_KEEPALIVE = b'\x05\x00\x00'

# Command IDs
CMD_START_LIVE_STREAM = 1
CMD_STOP_LIVE_STREAM  = 2
CMD_SET_OPTIONS       = 7  # used for time sync

# Packet types
TYPE_COMMAND = b'\x04\x00\x00'
TYPE_VIDEO   = b'\x01\x00\x00'

VIDEO_HEADER_SIZE = 12  # bytes to skip before H.265 Annex B data


def pack_packet(payload: bytes) -> bytes:
    """Prepend 4-byte little-endian length and return full packet."""
    return struct.pack('<I', len(payload) + 4) + payload


def make_command(cmd_id: int, seq: int, proto: bytes = b'') -> bytes:
    """Build a command packet."""
    header = (
        TYPE_COMMAND
        + struct.pack('<H', cmd_id)
        + b'\x02'
        + struct.pack('<I', seq)[:3]
        + b'\x80\x00\x00'
    )
    return header + proto


def send(sock: socket.socket, payload: bytes):
    sock.sendall(pack_packet(payload))


def main():
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(10)

    sys.stderr.write(f'Connecting to {CAMERA_IP}:{CAMERA_PORT}...\n')
    sys.stderr.flush()
    sock.connect((CAMERA_IP, CAMERA_PORT))
    sys.stderr.write('Connected.\n')
    sys.stderr.flush()

    seq = 0

    # Handshake
    send(sock, PKT_SYNC)
    send(sock, PKT_KEEPALIVE)

    # Sync local time to camera (SetOptions, cmd_id=7)
    now_ms = int(time.time() * 1000)
    time_proto = b'\x0a\x02\x0c\x0d' + b'\x12\x06' + struct.pack('<q', now_ms)[:6]
    send(sock, make_command(CMD_SET_OPTIONS, seq, time_proto))
    seq += 1
    time.sleep(0.3)

    # Start live stream (1080p30 preview)
    send(sock, make_command(CMD_START_LIVE_STREAM, seq))
    seq += 1
    sys.stderr.write('Live stream started.\n')
    sys.stderr.flush()

    buf = b''
    sock.settimeout(2)
    t_keepalive = time.time()

    while True:
        # Send keepalive every 2s
        if time.time() - t_keepalive > 2.0:
            try:
                send(sock, PKT_KEEPALIVE)
            except Exception:
                pass
            t_keepalive = time.time()

        try:
            chunk = sock.recv(131072)
            if not chunk:
                sys.stderr.write('Camera disconnected.\n')
                sys.stderr.flush()
                break
            buf += chunk
        except socket.timeout:
            continue
        except Exception as e:
            sys.stderr.write(f'Recv error: {e}\n')
            sys.stderr.flush()
            break

        # Parse all complete packets from buffer
        while len(buf) >= 4:
            pkt_len = struct.unpack('<I', buf[:4])[0]
            if len(buf) < pkt_len:
                break

            pkt = buf[4:pkt_len]
            buf = buf[pkt_len:]

            if len(pkt) < VIDEO_HEADER_SIZE + 1:
                continue

            # Video packet: write H.265 Annex B data to stdout
            if pkt[:3] == TYPE_VIDEO:
                video_data = pkt[VIDEO_HEADER_SIZE:]
                if video_data:
                    sys.stdout.buffer.write(video_data)
                    sys.stdout.buffer.flush()


if __name__ == '__main__':
    main()
