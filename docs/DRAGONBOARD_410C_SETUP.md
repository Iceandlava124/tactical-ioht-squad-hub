# DragonBoard 410c — final bench setup (Option A)

Date: 2026-12-25

## Software (latest officially supported)
- **Linaro Debian 21.12 developer image** (`linaro-sid-developer-dragonboard-410c-1125`)
- **Kernel**: `5.15.0-qcomlt-arm64 #252 SMP PREEMPT Thu Dec 16 14:33:31 UTC 2021 aarch64`
- Verified newest official 96Boards DragonBoard 410c release in `builds-96boards-org.s3.amazonaws.com`
  (`linaro/debian/latest/` is only an alias to 21.12; no newer kernel/firmware release exists).
- Bootloader/firmware: `dragonboard-410c-bootloader-emmc-linux-176`, MD5-verified.
- Apt source pinned to verified Debian snapshot `20211220T000000Z sid` (exact matching packages; no usrmerge/libc conflict), with `/etc/apt/apt.conf.d/99snapshot-valid-until` (`Acquire::Check-Valid-Until "false";`) so plain `sudo apt update` works without the expired-Release error.
- Compatible project packages from verified Debian snapshot `20211220T000000Z`: `mosquitto 2.0.11-1`, `mosquitto-clients`, `ttyd 1.6.3+20210924-1`, `python3.10 3.10.1-2` (+ venv/dev), `python3-pip`, `build-essential`, `libusb-1.0-0`.
- Python venv `/opt/mdp-venv` (Python 3.10.1) with latest compatible project deps: `paho-mqtt 1.6.1`, `pycryptodome 4.8.0`, `cryptography 51.0.1`; project installed editable from `/home/linaro/mdp`; `4/4` smoke tests pass on the board.
- `dpkg --audit` clean; `apt-get -s upgrade` reports 0 pending; Mosquitto pub/sub smoke test `MQTT_OK`.

## MQTT broker (bench-only anonymous)
- `/etc/mosquitto/conf.d/tactical-ioht.conf`: `listener 1883 0.0.0.0` (TCP) + `listener 9001 0.0.0.0` (`protocol websockets`), `allow_anonymous true`.
- Dashboard connects to `ws://<board-ip>:9001/mqtt`.

## Wi-Fi / SSH
- WCN3620 2.4 GHz Wi-Fi via NetworkManager profile (SSID/password **not committed**; configure locally via `nmcli` or `nmtui`, see `.env.example`).
- SSH key: generate your own keypair and copy the public key to `~linaro/.ssh/authorized_keys`.
- DHCP IP changes on this router; assign a static IP via your NetworkManager profile (example: `192.168.1.50/24`, gateway `192.168.1.1`) using `nmcli` or `nmtui`.
- SSH: `ssh -i ...\sshkey\id_ed25519 linaro@192.168.1.50`.

## Hub pipeline (live on the board)
- systemd units `squad-hub.service` (ingest `127.0.0.1:5000`, `/health`) and `squad-hub-rx.service` (MQTT `mdp/+/vitals` → verify → spool → ACK → POST `/ingest`), enabled + active.
- User `squadhub`, data dir `/var/lib/squad-hub` (`hub.db`, `telemetry_state.sqlite3`, `telemetry_outbox.sqlite3`), PSK in `/etc/squad-hub/accumulator.env` (`MDP_PSK_HEX=000102...0f`, bench-only).
- Fix applied to `security/aead.py`: `sqlite3.connect(..., check_same_thread=False)` — required because paho-mqtt calls `handle_message` on its network thread while `FrameVerifier` opens SQLite in the main thread (without it, every frame was falsely rejected as "auth failure or malformed").
- Verified end-to-end with classic ESP32 DevKit (COM6, PlatformIO `platformio.ini`, `256dpi/MQTT`, `sparkfun/SparkFun MAX3010x`): AES-GCM frames → accumulator verified + ACK → Hub ingest → SQLite `readings` (19+ rows). `SIMULATE_VITALS 0` with real MAX30102 (VIN→3.3 V, GND→GND, SDA→GPIO21, SCL→GPIO22, INT/RDY unused) produced live `hr=82 spo2=83`; continuous telemetry requires a finger on the sensor.

## Web access (permanent)
- **Hub status page**: `http://<board-ip>:8080` — `hub-status-web.service` (stdlib Python, auto-refresh 15s) shows kernel, uptime, Wi‑Fi IP, service states, and SQLite hub/outbox/dead-letter counts.
- **Browser Linux terminal**: `ttyd 1.6.3+20210924-1` installed from the compatible 2021 snapshot; `ttyd.service` enabled.
- `/etc/default/ttyd`: `TTYD_OPTIONS="-i 0.0.0.0 -p 7681 -O login"`.
- Open `http://<board-ip>:7681` in a browser for a full authenticated Linux terminal (xterm.js + real `login`).
- For localhost tunneling: `ssh -L 7681:127.0.0.1:7681 linaro@<board-ip>` then `http://localhost:7681`.
- SSH also available: `ssh -i <your-key> linaro@<board-ip>`.

## HDMI (real Linux login on HDMI)
- Kernel driver `msm` / MDSS + ADV7533 bridge loads; EDID read (Mi TV); 31 modes from 3840x2160 down to 640x480.
- Root cause of earlier blank HDMI: console-only 21.12 image leaves DRM CRTC 53 disabled (`enable=0`, `plane_mask=0`); `fbcon` never binds a plane on this 2021 msm DRM (`/dev/fb0` stays black).
- Fix: `/usr/local/bin/hdmi-vt` (small C program using kernel DRM ioctls, libc 2.33 compatible) reads the live Linux VT screen `/dev/vcsa1` (real `getty@tty1` output including `linaro-developer login:`) and renders it into a 1280x720 DRM framebuffer on CRTC 53 / connector 32 with a public-domain 8x8 font, holding DRM master forever. `hdmi-vt.service` enabled + active (`Restart=no`, no flicker); replaces the earlier solid-colour `hdmi-keeper.service`.
- Verified live state: `STATUS=connected`, `ENABLED=enabled`, `crtc[53] enable=1 active=1 plane_mask=1 connector_mask=1 encoder_mask=1`, mode 1280x720@60; `/dev/vcs1` contains `linaro-developer login:`.
- Typing at the HDMI login uses the real Linux `login`/`getty` on `tty1` (keyboard via USB-A on the board). Browser terminal (`ttyd :7681`) and SSH remain available as additional access paths.

## Rollback / recovery
- EDL/QDL via WSL2 + usbipd (`--no-zlp-aware-host`), or fastboot (Vol- + power).
- Known-good staged images in `C:\Users\gudae\AppData\Local\Temp\opencode\db410c\`:
  - `boot-linaro-sid-dragonboard-410c-1125.img`
  - `linaro-sid-developer-dragonboard-410c-1125-wifi.img` (21.12 rootfs + Wi-Fi + SSH key)
- Working-state snapshot: `C:\Users\gudae\AppData\Local\Temp\opencode\final-working-state.tgz`.
