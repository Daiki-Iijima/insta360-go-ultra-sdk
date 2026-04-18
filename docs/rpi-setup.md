# Raspberry Pi Zero 2W Setup Guide

Intercept camera traffic without breaking your PC's internet connection.

## Hardware

| Part | Purpose |
|------|---------|
| Raspberry Pi Zero 2W | Proxy / capture node |
| TP-Link Archer T2U Nano | 5GHz USB WiFi (connects to camera) |
| Micro USB OTG adapter | Mount T2U Nano on RPi |

**Why two WiFi adapters:**
- RPi built-in (`wlan0`) → stays on home network → SSH access maintained
- T2U Nano (`wlan1`) → connects to camera's 5GHz AP → packet capture / API calls

## OS

Raspberry Pi OS Lite 64-bit (Debian trixie, tested with kernel 6.12.75).

Flash with [Raspberry Pi Imager](https://www.raspberrypi.com/software/).
In advanced settings: enable SSH, set WiFi credentials for home network.

## Driver Installation (T2U Nano = RTL8811AU)

```bash
# Install prerequisites
sudo apt update
sudo apt install -y dkms git linux-headers-rpi-v8 bc

# Clone and install driver
git clone https://github.com/morrownr/8821au-20210708.git
cd 8821au-20210708
sudo ./install-driver.sh
# Answer "n" to config edit, reboot when asked
```

After reboot, `ip link show` should list `wlan1`.

## Connect wlan1 to Camera

```bash
# Prevent NetworkManager from reverting to managed mode
sudo nmcli connection add \
  type wifi ifname wlan1 con-name insta360 \
  ssid "GO Ultra XXXXXX.OSC" \
  -- wifi-sec.key-mgmt wpa-psk \
  wifi-sec.psk "YOUR_CAMERA_PASSWORD"

sudo nmcli connection up insta360 ifname wlan1
```

Verify:
```bash
ip addr show wlan1       # should show 192.168.42.x
ping -c 2 192.168.42.1   # camera should respond
```

## Run the Stream Script

```bash
# On the RPi
python3 scripts/stream.py

# On Mac (pipe to ffplay)
ssh pi@<RPi_IP> 'python3 /path/to/stream.py' | ffplay -f hevc -i pipe:0
```

## Packet Capture (optional)

For deep protocol analysis, capture raw 802.11 frames:

```bash
# Set wlan1 to monitor mode (camera's channel is 36)
sudo systemctl stop NetworkManager  # or unmanage wlan1
sudo ip link set wlan1 down
sudo iw dev wlan1 set type monitor
sudo ip link set wlan1 up
sudo iw dev wlan1 set channel 36

# Capture for 60 seconds
sudo tcpdump -i wlan1 -w capture.pcap

# Transfer to Mac
scp pi@<RPi_IP>:~/capture.pcap .
```

Open in Wireshark. Decrypt WPA2:
```
Edit → Preferences → Protocols → IEEE 802.11
→ Enable decryption ✅
→ Edit → + → wpa-pwd → YOUR_PASSWORD:YOUR_SSID
```
