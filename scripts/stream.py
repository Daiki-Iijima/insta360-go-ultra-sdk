#!/usr/bin/env python3
"""
Insta360 GO Ultra / GO 3S - Live Stream to stdout (Annex B elementary stream)

Usage (Mac):
    # GO Ultra (H.265):
    ssh pi@<RPi_IP> 'python3 stream.py' | ffplay -f hevc -i pipe:0

    # GO 3S (H.264 preview, no IDR frames — needs -flags2 +showall):
    ssh pi@<RPi_IP> 'python3 stream.py --model go3s' | ffplay -f h264 -flags2 +showall -i pipe:0

    # With lower latency:
    ssh pi@<RPi_IP> 'python3 stream.py' | ffplay -f hevc -fflags nobuffer -flags low_delay -i pipe:0

The script logs the detected codec (H.264 / H.265) to stderr on the first
video packet, so you know which `-f` flag to pass to ffplay.
"""
import argparse
import os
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

VIDEO_HEADER_SIZE = 12  # bytes to skip before Annex B data

# GO 3S sub-types within 01-type packets (byte 3):
#   0x20 = video (Annex B at offset 12), 0x30 = gyro block, 0x40 = sensor floats
GO3S_SUBTYPE_VIDEO = 0x20

# StartLiveStream protobuf payload required by GO 3S (GO Ultra accepts empty).
# Fields: enableVideo=True, videoBitrate=40, resolution=RES_1920_1080P30(29),
#         enableGyro=True, videoBitrate1=40, resolution1=RES_424_240P15(34),
#         previewStreamNum=1
START_STREAM_PROTO = bytes.fromhex('10013028381d4001482850225801')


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


def detect_codec(pkt: bytes, offset: int) -> str:
    """Guess H.264 vs H.265 from the first NAL unit header byte."""
    if pkt[offset:offset + 4] == b'\x00\x00\x00\x01':
        start = offset + 4
    elif pkt[offset:offset + 3] == b'\x00\x00\x01':
        start = offset + 3
    else:
        return 'unknown'
    if start >= len(pkt):
        return 'unknown'
    b = pkt[start]
    # H.265 NAL header: forbidden bit 0 + 6-bit type + layer-id MSB (usually 0)
    # => even byte (VPS=0x40, SPS=0x42, PPS=0x44, IDR=0x26).
    # H.264 stream-leading NALs are odd (SPS=0x67, AUD=0x09, IDR=0x65).
    return 'hevc' if b & 0x01 == 0 else 'h264'


def main():
    parser = argparse.ArgumentParser(description='Insta360 live stream to stdout')
    parser.add_argument('--model', choices=['ultra', 'go3s'], default='ultra',
                        help='camera model (default: ultra)')
    parser.add_argument('--ip', default=CAMERA_IP, help=f'camera IP (default: {CAMERA_IP})')
    args = parser.parse_args()

    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.settimeout(10)

    sys.stderr.write(f'Connecting to {args.ip}:{CAMERA_PORT}...\n')
    sys.stderr.flush()
    sock.connect((args.ip, CAMERA_PORT))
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
    # GO Ultra starts streaming with an empty payload; GO 3S (like other
    # Insta360 models) requires explicit stream parameters.
    start_proto = START_STREAM_PROTO if args.model == 'go3s' else b''
    send(sock, make_command(CMD_START_LIVE_STREAM, seq, start_proto))
    seq += 1
    sys.stderr.write('Live stream started.\n')
    sys.stderr.flush()

    buf = b''
    sock.settimeout(2)
    t_keepalive = time.time()
    codec_reported = False

    try:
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

                # Video packet: write Annex B data to stdout
                if pkt[:3] == TYPE_VIDEO:
                    # GO 3S multiplexes telemetry in 01-type packets:
                    # byte 3 = 0x20 video, 0x30 gyro block, 0x40 sensor floats.
                    if args.model == 'go3s' and pkt[3] != GO3S_SUBTYPE_VIDEO:
                        continue
                    if not codec_reported:
                        codec = detect_codec(pkt, VIDEO_HEADER_SIZE)
                        sys.stderr.write(
                            f'Video codec: {codec} '
                            f"(use ffplay -f {codec if codec != 'unknown' else 'hevc'})\n"
                        )
                        sys.stderr.flush()
                        codec_reported = True
                    video_data = pkt[VIDEO_HEADER_SIZE:]
                    if video_data:
                        sys.stdout.buffer.write(video_data)
                        sys.stdout.buffer.flush()
    except KeyboardInterrupt:
        sys.stderr.write('\nInterrupted.\n')
    except BrokenPipeError:
        sys.stderr.write('Player closed the pipe.\n')
    finally:
        # Redirect stdout to devnull so the interpreter's exit-time flush
        # doesn't raise BrokenPipeError when the player is already gone.
        try:
            devnull = os.open(os.devnull, os.O_WRONLY)
            os.dup2(devnull, sys.stdout.fileno())
        except Exception:
            pass
        # Tell the camera to stop streaming and close the connection
        sys.stderr.write('Stopping live stream...\n')
        sys.stderr.flush()
        try:
            sock.settimeout(1)
            send(sock, make_command(CMD_STOP_LIVE_STREAM, seq))
            time.sleep(0.2)
        except Exception:
            pass
        try:
            sock.close()
        except Exception:
            pass
        sys.stderr.write('Done.\n')
        sys.stderr.flush()


if __name__ == '__main__':
    main()
