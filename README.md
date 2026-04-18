# Insta360 GO Ultra — Reverse Engineered API

Unofficial reverse engineering of the **Insta360 GO Ultra** camera's WiFi protocol.
Goal: control the camera and stream video without the official app.

> **Status:** Working live stream preview, photo/video capture, file listing.

## What Works

| Feature | Status |
|---------|--------|
| Live stream → Mac preview (H.265) | ✅ |
| Take photo | ✅ |
| Start / stop video recording | ✅ |
| List files on camera | ✅ |
| Get camera info / firmware version | ✅ |

## How It Works

The camera creates a 5GHz WiFi hotspot (`GO Ultra XXXXXX.OSC`).
All control happens over **TCP port 6666** using **Google Protocol Buffers**.

```
[PC / RPi]  ──TCP:6666──  [Insta360 GO Ultra]
```

The `.OSC` suffix in the SSID refers to Open Spherical Camera protocol,
but the actual primary API is the custom protobuf protocol on port 6666,
not the standard OSC HTTP API.

## Quick Start

### Requirements

- Python 3.8+
- `protobuf==3.20.3` (`pip install protobuf==3.20.3`)
- Protobuf definitions: clone [RigacciOrg/insta360-wifi-api](https://github.com/RigacciOrg/insta360-wifi-api) and put its `pb2/` folder in `scripts/`
- Connected to camera's WiFi (`GO Ultra XXXXXX.OSC`)

### Live Stream Preview

```bash
# Install ffmpeg (Mac)
brew install ffmpeg

# Connect to camera WiFi, then:
python3 scripts/stream.py | ffplay -f hevc -i pipe:0

# Via Raspberry Pi Zero 2W (recommended — keeps PC on home WiFi):
ssh pi@<RPi_IP> 'python3 stream.py' | ffplay -f hevc -i pipe:0
```

### Explore Protocol

```bash
# Print all packet types for 10 seconds after StartLiveStream
python3 scripts/probe.py 10
```

## Protocol Summary

**Transport:** TCP `192.168.42.1:6666`

**Packet framing:**
```
[4B length LE] [payload]
```

**Payload types:**

| Prefix | Type |
|--------|------|
| `06 00 00` | Sync handshake |
| `05 00 00` | Keepalive (every 2s) |
| `04 00 00` | Command / Response (protobuf) |
| `01 00 00` | Video data (H.265 Annex B, offset 12) |

Full protocol details: [`docs/protocol.md`](docs/protocol.md)

## Hardware Setup (Raspberry Pi Zero 2W)

Using an RPi as a transparent relay lets you:
- Keep your PC on home WiFi while talking to the camera
- Capture raw 802.11 frames for deeper analysis

Setup guide: [`docs/rpi-setup.md`](docs/rpi-setup.md)

## Roadmap

- [ ] Rust client (`tokio` + `prost`)
- [ ] TUI controller (`ratatui`)
- [ ] File download over TCP
- [ ] Decode video stream natively (without ffplay)
- [ ] Map remaining unknown packet types
- [ ] Explore ports 11009 / 12345

## Credits

- [`RigacciOrg/insta360-wifi-api`](https://github.com/RigacciOrg/insta360-wifi-api) — protobuf definitions extracted from APK
- [`morrownr/8821au-20210708`](https://github.com/morrownr/8821au-20210708) — RTL8811AU driver for Raspberry Pi

## Disclaimer

This project is for educational and interoperability purposes only.
Tested on firmware v1.5.47. Use at your own risk.
