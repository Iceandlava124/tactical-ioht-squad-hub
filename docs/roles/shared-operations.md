# Shared Operations — All 5 Team Members

These jobs belong to the **whole team**. We divide them so nobody is overloaded.
(R = Responsible/does it, A = Accountable/final check, C = Consulted.)

| Task | M1 ECE | M2 E&C | M3 DS1 | M4 DS2 | M5 Cyber |
|---|---|---|---|---|---|
| Wiring / sensor / RF bench | **R/A** | C | C | – | – |
| ESP32 firmware + Hub services | C | **R/A** | – | C | C |
| Signal filtering / alert rules | C | C | **R/A** | C | – |
| Dashboard / analytics / charts | – | C (plumbing) | C | **R/A** | – |
| Crypto / threat model / hardening | – | C | – | – | **R/A** |
| Unit + crypto tests (`tests/`, `security/`) | – | **A** | C | C | **R** |
| Bench failure lab (`TEST_PLAN.md`) | **R** (hardware/power) | **R/A** (services) | C | C | **R** (tamper/replay) |
| Documentation updates | C | **A** | C | **R** (role handbooks) | C |
| GitHub pushes / CI green | – | **R/A** | – | – | C (security review) |
| Bench uptime / recovery | C | **R/A** | – | – | – |

## Everyday commands (first-year cheat sheet)

**Run tests on laptop (PowerShell):**
```powershell
cd <REPO>
& <REPO>\.venv\bin\python.exe -m unittest discover -s tests -v
& <REPO>\.venv\bin\python.exe -m unittest discover -s security -p 'test_*.py' -v
```
Expected: `4/4 OK` and `14/14 OK`.

**Check the live board:**
```powershell
$key = "<PATH_TO_YOUR_SSH_PRIVATE_KEY>"
ssh -i $key linaro@192.168.1.50 'bash /tmp/final_verify.sh'
```
Expected: kernel `5.15.0-qcomlt-arm64`, HDMI `connected/enabled`,
`hdmi-vt`, `ttyd`, `mosquitto`, `squad-hub`, `squad-hub-rx` all active,
`dpkg --audit` clean, `0 upgraded`.

**Read live readings:**
```powershell
ssh -i $key linaro@192.168.1.50 'journalctl -u squad-hub.service -f'
```

**GitHub (only M2 pushes to `main`):**
```powershell
git status
git add -A
git commit -m "Short description of change"
git push origin main
```
GitHub Actions CI runs automatically: Python unit tests, crypto tests,
dashboard build. Wait for ✅ before announcing done.

## Rules for a happy team

1. **Never commit secrets**: real Wi‑Fi password, SSH private key, production PSK.
   See [../../.env.example](../../.env.example) and [../../CONTRIBUTING.md](../../CONTRIBUTING.md).
2. **One person changes the board at a time**; tell the group before restarting a
   service or reflashing.
3. **Write before you flash**: note the current state (IP, LEDs, last Hub row).
4. **If broken, recover** using [../DRAGONBOARD_410C_SETUP.md](../DRAGONBOARD_410C_SETUP.md)
   — M2 owns fastboot/EDL/QDL recovery.
5. **Label claims**: code fact / bench assumption / known limitation / future idea.

## When something fails, check in this order

1. Power & LEDs (M1) — 12 V on? LED1 blinking?
2. Wi‑Fi & IP (M1/M2) — same subnet? AP isolation off? ping `192.168.1.50`?
3. Services (M2) — `systemctl is-active mosquitto squad-hub squad-hub-rx`
4. Crypto/ACK (M5) — `journalctl -u squad-hub-rx.service` for `rejected frame`
5. Data/dashboard (M3/M4) — `/health`, `/var/lib/squad-hub/hub.db`, browser WS `9001`

## Related docs

- [../LEARNING_PATH.md](../LEARNING_PATH.md) — 11-module step-by-step course
- [../TUTOR_PROMPT.md](../TUTOR_PROMPT.md) — general project tutor
- [../TEST_PLAN.md](../TEST_PLAN.md) — bench failure lab
- [../RUNBOOK.md](../RUNBOOK.md) — service start/stop, health SQL, diagnostics
- [../DRAGONBOARD_410C_SETUP.md](../DRAGONBOARD_410C_SETUP.md) — full board setup & recovery
