"""Packet validation for decrypted telemetry payloads.

The Security/Wi-Fi accumulator layer hands us a dict with the vitals plus
optional MQTT link metrics (rssi/snr).  We validate ranges defensively: a
corrupt or out-of-range reading is rejected at the edge rather than being
inserted into the store or triggering a false alert.  Numbers are coerced
from strings when possible because JSON over the air sometimes arrives as
text.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Mapping


class ValidationError(ValueError):
    """Raised when an incoming packet fails validation."""


@dataclass(frozen=True)
class Reading:
    soldier_id: int
    timestamp: int
    hr_bpm: float
    spo2_pct: float
    battery_pct: float
    alert_flag: int
    rssi: float | None = None
    snr: float | None = None
    # AEAD sequence number. Optional for callers without link framing, but the
    # accumulator always supplies it: (soldier_id, seq_num) is the Hub's
    # idempotency key for outbox retries.
    seq_num: int | None = None


# Physiologically / technologically sane bounds.  These are wider than the
# alert thresholds: a reading can be valid but still critical.
_BOUNDS: dict[str, tuple[float, float]] = {
    "hr_bpm": (0.0, 300.0),
    "spo2_pct": (0.0, 100.0),
    "battery_pct": (0.0, 100.0),
    "rssi": (-150.0, 0.0),   # dBm, always negative in practice
    "snr": (-30.0, 60.0),    # dB
}


def _as_number(raw: Any, field: str) -> float:
    try:
        value = float(raw)
    except (TypeError, ValueError):
        raise ValidationError(f"{field} is not a number: {raw!r}") from None
    if value != value or value in (float("inf"), float("-inf")):  # NaN / inf
        raise ValidationError(f"{field} must be finite: {raw!r}")
    return value


def validate(payload: Mapping[str, Any]) -> Reading:
    """Validate and normalize a decrypted packet.

    Required keys: soldier_id, timestamp, hr_bpm, spo2_pct, battery_pct,
    alert_flag.  Optional: rssi, snr.
    """
    required = (
        "soldier_id", "timestamp", "hr_bpm", "spo2_pct",
        "battery_pct", "alert_flag",
    )
    missing = [key for key in required if key not in payload]
    if missing:
        raise ValidationError(f"missing field(s): {', '.join(missing)}")

    # Identity and time are integers.
    try:
        soldier_id = int(payload["soldier_id"])
        timestamp = int(payload["timestamp"])
    except (TypeError, ValueError):
        raise ValidationError("soldier_id and timestamp must be integers") from None
    if not (0 < soldier_id <= 0xFFFF):
        raise ValidationError("soldier_id out of range (1..65535)")
    if timestamp <= 0:
        raise ValidationError("timestamp must be a positive epoch value")

    hr = _as_number(payload["hr_bpm"], "hr_bpm")
    spo2 = _as_number(payload["spo2_pct"], "spo2_pct")
    battery = _as_number(payload["battery_pct"], "battery_pct")

    # 0=NORMAL, 1=WARNING, 2=CRITICAL (mirrors src/payload.h).
    try:
        alert_flag = int(payload["alert_flag"])
    except (TypeError, ValueError):
        raise ValidationError("alert_flag must be 0, 1, or 2") from None
    if alert_flag not in (0, 1, 2):
        raise ValidationError("alert_flag must be 0, 1, or 2")

    rssi = snr = None
    if payload.get("rssi") is not None:
        rssi = _as_number(payload["rssi"], "rssi")
    if payload.get("snr") is not None:
        snr = _as_number(payload["snr"], "snr")

    seq_num = None
    if payload.get("seq_num") is not None:
        try:
            seq_num = int(payload["seq_num"])
        except (TypeError, ValueError):
            raise ValidationError("seq_num must be an integer") from None
        if not (0 <= seq_num <= 0xFFFFFFFF):
            raise ValidationError("seq_num out of range (0..4294967295)")

    for name, value in (
        ("hr_bpm", hr), ("spo2_pct", spo2), ("battery_pct", battery),
        ("rssi", rssi), ("snr", snr),
    ):
        if value is None:
            continue
        low, high = _BOUNDS[name]
        if not (low <= value <= high):
            raise ValidationError(
                f"{name} out of range ({value} not in [{low}, {high}])"
            )

    return Reading(
        soldier_id=soldier_id,
        timestamp=timestamp,
        hr_bpm=hr,
        spo2_pct=spo2,
        battery_pct=battery,
        alert_flag=alert_flag,
        rssi=rssi,
        snr=snr,
        seq_num=seq_num,
    )
