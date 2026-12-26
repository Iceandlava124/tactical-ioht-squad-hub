# Seat M5 — Cybersecurity Engineer (First Year)

> **Your job in one line:** make sure nobody can read, change, or re-send a
> soldier's health message without us noticing.

Start simple: you don't need to know advanced maths. We learn what each security
piece *does*, then read the exact code that does it.

## 1. Plain English + mini-glossary

| Word | Meaning here |
|---|---|
| **Encryption** | Scrambling a message so only someone with the key can read it. |
| **Key / PSK** | A 16-byte secret both ends know (our bench key is a test vector, **not** production). |
| **AES-128-GCM** | Our encryption method: hides the data **and** adds a 16-byte "seal" (tag) that breaks if anything is changed. |
| **Tag / MAC** | The seal at the end of the message. Change one bit → tag fails → message rejected. |
| **Nonce** | A unique number used once per message. Reusing it with the same key is dangerous. |
| **AAD** | Extra data that is **not hidden** but **is sealed** (our cleartext header). |
| **Replay attack** | An attacker records a real message and sends it again later. |
| **Sequence number (`seq`)** | A counter that only goes up; lets us notice old/replayed messages. |
| **Threat model** | A list of "who could attack what, and what we do/don't protect". |
| **MITM** | "Man in the middle": someone intercepting/altering traffic between devices. |
| **TLS** | Encryption for the network connection itself (used by HTTPS; **not** on our bench broker). |

## 2. What already works on our bench

**32-byte encrypted frame** (from ESP32 to accumulator):
```
[0..1]   soldier_id (clear, sealed)
[2..5]   seq_num    (clear, sealed)
[6..15]  ciphertext (10 bytes: hidden vitals)
[16..31] tag        (16-byte seal)
```
- **Nonce** = `soldier_id(2) || seq_num(4) || 000000000000` — unique per `(soldier, seq)`.
- **AAD** = first 6 bytes (`soldier_id + seq_num`); changing them breaks the tag.
- **Plaintext (10 B)** = `soldier_id | timestamp | hr | spo2 | battery | alert`.
- Replay state in `node_state(soldier_id, last_seq)`: authentic old frame is
  recognised as a replay (priority ACK only, not delivered again); forged frames
  never advance state.
- `verify_for_ack(frame, advance=False)` separates **authentic replay** from
  **forged/malformed**; `commit_seq()` runs only after the outbox spool write.
- 14/14 crypto tests pass locally and in GitHub CI. We fixed a real portability
  bug: `cryptography.exceptions.InvalidTag` is caught explicitly across versions.
- Verified on bench: ESP32 mbedTLS GCM and Python AES-GCM produce identical bytes.

**What we deliberately do NOT claim (bench-only gaps):**
- Anonymous plaintext MQTT broker: anyone on the hotspot can publish fake
  `tactical/#` telemetry or fake `mdp/<node>/ack` packets.
- Application ACK is **unauthenticated** (it has no GCM tag).
- The bench PSK `000102030405060708090a0b0c0d0e0f` is a public test vector.
- No protection against jamming/DoS, metadata visibility, or a compromised key.

## 3. Learn step by step (from zero)

**Stage 1 — Secrets & codes (1–2 hrs)**
- Symmetric key: same secret to lock and unlock. Why sharing it safely is hard.
- XOR and why "just scrambling" is not enough.

**Stage 2 — Confidentiality vs integrity (2 hrs)**
- Encryption hides; a **tag** detects tampering. Why you need both (AES-GCM).
- What happens if one bit of ciphertext, tag, or header changes.

**Stage 3 — Nonce & sequence numbers (2 hrs)**
- Why unique nonces matter; what goes wrong if a counter resets after reboot.
- Persistent NVS counter on ESP32; SQLite `node_state` on hub.

**Stage 4 — Replay vs authentication (2 hrs)**
- A replayed message is genuinely signed but old. How `last_seq` stops it.
- Why forged frames must never update `last_seq` (state poisoning).

**Stage 5 — Thread safety & real bugs (1–2 hrs)**
- Why SQLite had to be opened with `check_same_thread=False` in `security/aead.py`.
- Catch exceptions narrowly; never treat "library changed exception class" as "auth failed" without noticing (CI caught this!).

**Stage 6 — Threat modelling & production hardening (3 hrs)**
- Assets: vitals, node identity, hub DB. Adversary: someone on the hotspot.
- Trust boundaries: ESP32 ↔ broker ↔ hub ↔ dashboard.
- Hardening roadmap: broker username/password + TLS (`8883`/`wss`), random PSK
  provisioned in NVS/eFuse, authenticated ACK, key rotation.

## 4. Try it on the bench

| # | Exercise | What you should see |
|---|---|---|
| C1 | `python -m unittest discover -s security -p 'test_*.py' -v` | 14/14 OK (golden vectors, tamper, replay, wrong key) |
| C2 | In Python, flip 1 byte of a golden frame's tag, call `verify_for_ack` | `(False, None)`, `last_seq` unchanged |
| C3 | Verify same valid frame twice with `advance=False` + `commit_seq` | First fresh dict, second authentic replay (`None`) |
| C4 | Live tamper: `mosquitto_pub` a 40-byte packet with one changed byte to `mdp/<node>/vitals` | Accumulator logs `rejected frame ... auth failure or malformed`; no ACK |
| C5 | Read `docs/ADR-001-AES-GCM.md` and `docs/ADR-003-ACK-AUTH.md` | Explain nonce/AAD and ACK ordering |
| C6 | Read `.env.example` and `docs/SECURITY_CHECKLIST.md` | List 3 production changes needed |

## 5. Check yourself (answer out loud)

1. What is the difference between encryption and authentication?
2. What breaks if two messages use the same key **and** the same nonce?
3. Why is a replay not caught by the GCM tag alone?
4. Why is the bench application ACK not trustworthy, and how would you fix it?
5. Name two things our threat model does **not** cover.

## 6. Prompts for your AI tutor (copy-paste)

> You are teaching me (a **first-year cybersecurity student**) my part of the
> Tactical IoHT Squad Hub. Explain from zero with everyday analogies, define
> every technical word, avoid heavy maths, and use only
> `docs/roles/00-first-year-primer.md`, `docs/roles/05-cybersecurity.md`,
> `docs/ADR-001-AES-GCM.md`, `docs/ADR-003-ACK-AUTH.md`,
> `docs/SECURITY_CHECKLIST.md`, `security/aead.py`, and
> `security/test_helpers.py`. For each topic: threat → simple explanation →
> exact file/test → one small exercise → one short checkpoint question. Wait for
> my answer. Never claim the bench broker is secure; label bench-only assumptions.

**Good follow-up prompts:**
- "Explain AES-GCM like a sealed envelope with a wax stamp; map envelope/seal to our 32-byte frame."
- "Why does changing `seq_num` break the tag even though `seq_num` is sent in clear?"
- "Explain the difference between authentication and replay protection with a concert-ticket analogy."
- "Walk me through `verify_for_ack(advance=False)` and why `commit_seq` is called after the outbox write."
- "Quiz me on nonces, tags, replays, and bench limitations; grade honestly."

## 7. What to hand in

- Diagram of the 32-byte frame with every field and its role.
- Output of C1 (14/14 OK) + one tamper/replay test result.
- Short "Top 3 production security fixes" list (broker TLS/auth, random PSK, authenticated ACK).
