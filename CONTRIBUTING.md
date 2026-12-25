# Contributing

Thank you for helping improve the Tactical IoHT Squad Hub.

## Development workflow
1. Fork / branch from `main`.
2. Install with `python -m pip install -e ".[security]"` (Python >= 3.10).
3. Run `python -m unittest discover -s tests -v` before opening a PR.
4. Keep bench-only credentials (PSK, Wi-Fi SSID/password, static IPs, SSH keys) **out of commits** — use `.env` / `/etc/squad-hub/accumulator.env` and `.env.example` as a template.
5. Update `docs/` when changing the protocol, ACK ordering, or hardware setup.

## Security notes
- The default `MDP_PSK_HEX=000102030405060708090a0b0c0d0e0f` and anonymous MQTT broker are **bench-only**. Generate a random 16-byte key and enable broker authentication for any real deployment.
- Never commit real Wi-Fi passwords, SSH private keys, or production PSKs.

## Hardware docs
- `docs/DRAGONBOARD_410C_SETUP.md` — exact DragonBoard 410c + ESP32 bench setup, systemd units, HDMI/ttyd/SSH/MQTT access, and recovery notes.
