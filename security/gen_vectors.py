#!/usr/bin/env python3
"""Generate known-answer test vectors for cross-checking the C/ESP32 build.

Run once on any machine with a crypto backend, paste the printed hex into
test_vectors.py. The values use the same AES-128-GCM parameters and the same
10-byte TelemetryPayload layout as src/payload.h and lora_aead.c.
"""
from security.test_helpers import encrypt_frame, vitals_payload, PSK

CASES = [
    (0x1234, 1, vitals_payload(0x1234, 1_700_000_000, 72, 98, 87, 0)),
    (0x0001, 2, vitals_payload(0x0001, 1_700_000_001, 80, 96, 50, 1)),
    (0xFFFF, 0x01020304, vitals_payload(0xFFFF, 0xDEADBEEF, 199, 91, 7, 2)),
]

def generate() -> list[str]:
    """Return one formatted line per vector (no side effects on import)."""
    lines = [f"PSK = {PSK.hex()}"]
    for sid, seq, pt in CASES:
        frame = encrypt_frame(sid, seq, pt, PSK)
        lines.append(f"sid={sid:#06x} seq={seq} pt={pt.hex()} "
                     f"-> frame={frame.hex()}")
    return lines


if __name__ == "__main__":
    for line in generate():
        print(line)
