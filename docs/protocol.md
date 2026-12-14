# Insta360 GO Ultra — Reverse Engineered Protocol

Discovered via packet capture + direct exploration on port 6666.

## Network

| Item | Value |
|------|-------|
| Camera IP (as AP) | `192.168.42.1` |
| Client IP (DHCP) | `192.168.42.x` |
| Primary API port | `6666/tcp` |
| HTTP port | `80/tcp` (returns error `1000` without proper auth) |
| HTTPS port | `61234/tcp` (unknown endpoints) |
| DNS | `53/tcp` (dnsmasq 2.85) |
| Camera firmware | v1.5.47 |
| Camera UUID | `insta360-1761dd7a-0c77-4510-9399-b45b0aef5304` |

## Port 6666 — Binary Protobuf Protocol

All communication happens over a persistent TCP connection.

### Packet Format

Every packet (sent and received) is framed as:

```
[length: 4 bytes LE] [payload]
```

`length` = total byte count including the length field itself.

### Payload Types

#### 1. Sync (`06 00 00`)
Sent by client immediately on connect.

```
06 00 00 73 79 4e 63 65 4e 64 69 6e 53
^type    ^"syNceNdinS" (magic string)
```

Camera responds with the same sync packet.

#### 2. Keepalive (`05 00 00`)
Sent every 2 seconds by both sides.

```
05 00 00
```

#### 3. Command (`04 00 00`)

Client → Camera:
```
04 00 00  [cmd_id: 2B LE]  02  [seq: 3B LE]  80 00 00  [protobuf payload]
^type     ^command ID       ^?  ^sequence #   ^fixed
```

Camera → Client (response):
```
04 00 00  [resp_code: 2B LE]  02  [seq: 3B LE]  80  [flags: 2B]  [protobuf payload]
```

Response codes:
| Hex | Decimal | Meaning |
|-----|---------|---------|
| `c8 00` | 200 | OK |
| `f4 01` | 500 | ERROR |
| `10 20` | 8208 | Notification: CaptureStatus |
| `06 20` | 8198 | Notification: StorageUpdate |

#### 4. Video Data (`01 00 00`)

Camera → Client (stream data):
```
01 00 00  [sub-type: 1B]  [timestamp: 4B LE]  [flags: 4B]  [payload...]
^type     ^see below       ^PTS (ms)           ^unknown
```

Elementary stream data starts at **byte offset 12** from the start of the payload.
Format: Annex B (start codes `00 00 00 01` or `00 00 01`) — H.265 on GO Ultra,
H.264 on GO 3S.

**Sub-type byte (offset 3)** — observed on GO 3S (gyro enabled):

| Sub-type | Content |
|----------|---------|
| `0x20` | Video (Annex B at offset 12) |
| `0x30` | Telemetry/gyro block (2812 bytes, doubles) |
| `0x40` | Sensor floats (20 bytes) |

The GO Ultra only emits video packets when `StartLiveStream` is sent with an
empty payload, so no filtering is needed there.

## Command IDs

| ID | Name |
|----|------|
| 1  | StartLiveStream |
| 2  | StopLiveStream |
| 3  | TakePicture |
| 4  | StartCapture |
| 5  | StopCapture |
| 6  | CancelCapture |
| 7  | SetOptions |
| 8  | GetOptions |
| 9  | SetPhotographyOptions |
| 10 | GetPhotographyOptions |
| 11 | GetFileExtra |
| 12 | DeleteFiles |
| 13 | GetFileList |
| 15 | GetCurrentCaptureStatus |

## Protobuf Definitions

The `.proto` definitions were extracted from the Insta360 Android APK (libOne.so).
See [`RigacciOrg/insta360-wifi-api`](https://github.com/RigacciOrg/insta360-wifi-api) for the full pb2 file set.

## Connection Sequence

```
Client                                    Camera
  |                                         |
  |--- [SYNC] 06 00 00 syNceNdinS -------> |
  |--- [KEEPALIVE] 05 00 00 -------------> |
  |                                         |
  |<-- [SYNC] 06 00 00 syNceNdinS -------- |
  |<-- [RESPONSE] ... -------------------- |
  |<-- [KEEPALIVE] 05 00 00 -------------- |
  |                                         |
  |--- [CMD] SetOptions (time sync) -----> |
  |<-- [RESP 200] ----------------------- |
  |                                         |
  |--- [CMD] GetOptions ---------------- > |
  |<-- [RESP 200] + camera info ---------- |
  |   firmwareRevision: "v1.5.47"          |
  |   camera_type: "Insta360 GO Ultra"     |
  |                                         |
  |--- [CMD] StartLiveStream ------------> |
  |<-- [RESP 200] ----------------------- |
  |<-- [VIDEO] 01 00 00 ... H.265 data --- |
  |<-- [VIDEO] 01 00 00 ... H.265 data --- |
  |    (continuous stream)                  |
  |                                         |
  |--- [KEEPALIVE] (every 2s) -----------> |
```

## Live Stream

Start: `CMD_START_LIVE_STREAM` (id=1).

- **GO Ultra**: empty protobuf payload works; H.265 video.
- **GO 3S**: requires explicit parameters (`enableVideo`, `videoBitrate`,
  `resolution`, `previewStreamNum`, ...); H.264 video. The camera may ignore
  the requested resolution (observed: 640×384 @ 25fps preview regardless of
  requesting 1080p30). Filter 01-type packets by sub-type `0x20`.

GO 3S H.264 preview structure (from packet capture):

- One NAL unit per `0x20` packet; SPS+PPS+slice share a packet every ~16 frames.
- **No IDR keyframes** — only non-IDR slices (type 1) with gradual
  intra-refresh, plus periodic SPS (type 7) / PPS (type 8).
- Decoders must not wait for a keyframe: use `ffplay -flags2 +showall`
  (or equivalent `AV_CODEC_FLAG2_SHOW_ALL`). Output is progressively valid
  after one refresh sweep (~16 frames).

Video arrives as `01 00 00` packets. Skip 12-byte header, then raw Annex B:

```bash
# Preview on Mac via SSH + ffplay
ssh pi@<RPi_IP> 'python3 stream.py' | ffplay -f hevc -i pipe:0
```

Resolution observed: 1920×1080 @ 30fps (configurable via StartLiveStream protobuf params).

## Unknown Ports

| Port | Notes |
|------|-------|
| 6666 | Primary API (documented above) |
| 11009 | No response to any known probe |
| 12345 | No response to any known probe |
| 61234 | HTTPS, returns 404 for all paths tried |
| 111 | rpcbind — standard Linux RPC |

## mDNS Discovery

Camera advertises `_FC9F5ED42C8A._tcp.local` on its WiFi network.
`FC9F5ED42C8A` is believed to be derived from camera serial/MAC.

TXT records from phone client:
```
n=<session_token_base64>
f=2457
IPv4=<phone_ip>
```
