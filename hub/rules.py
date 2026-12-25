"""Rule-based health alert engine.

Intentionally dependency-free: a handful of integer comparisons, no numpy, no
ML runtime.  Runs in microseconds, so it never becomes a CPU bottleneck on the
410c even at high packet rates.

Severity policy
---------------
CRITICAL
    * heart rate below hr_critical_low or above hr_critical_high
    * SpO2 below spo2_critical_low
    * the node raised its own alert_flag (distress button / local detection)
WARNING
    * heart rate below hr_warning_low or above hr_warning_high
    * SpO2 at or below spo2_warning_high (>= spo2_critical_low)
    * battery below battery_warning_low
NORMAL
    * everything else
"""
from __future__ import annotations

from dataclasses import dataclass

from .config import Thresholds
from .validation import Reading

NORMAL = "NORMAL"
WARNING = "WARNING"
CRITICAL = "CRITICAL"


def evaluate(reading: Reading, thresholds: Thresholds) -> str:
    """Return NORMAL / WARNING / CRITICAL for a validated reading.

    CRITICAL checks run first so the most severe condition always wins.
    """
    # --- CRITICAL ------------------------------------------------------------
    if (
        reading.hr_bpm < thresholds.hr_critical_low
        or reading.hr_bpm > thresholds.hr_critical_high
        or reading.spo2_pct < thresholds.spo2_critical_low
        or reading.alert_flag == 2
    ):
        return CRITICAL

    # --- WARNING -------------------------------------------------------------
    if (
        reading.hr_bpm < thresholds.hr_warning_low
        or reading.hr_bpm > thresholds.hr_warning_high
        or reading.spo2_pct <= thresholds.spo2_warning_high
        or reading.battery_pct < thresholds.battery_warning_low
        or reading.alert_flag == 1
    ):
        return WARNING

    return NORMAL


def is_alert(severity: str) -> bool:
    """Whether a reading should be mirrored to the alerts topic."""
    return severity in (WARNING, CRITICAL)
