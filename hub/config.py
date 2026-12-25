"""Configuration for the Squad Hub service.

Every value can be overridden with an environment variable so the same code
runs unchanged on a developer laptop and on the DragonBoard 410c.  Keeping the
configuration in one small module avoids scattered magic numbers and makes the
systemd unit trivial (it just sets a few env vars).
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field


def _get_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _get_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _get_bool(name: str, default: bool) -> bool:
    raw = os.environ.get(name)
    if raw is None:
        return default
    return raw.strip().lower() in ("1", "true", "yes", "on")


@dataclass(frozen=True)
class Thresholds:
    """Rule-engine thresholds (mirrors firmware config.h where applicable)."""

    hr_critical_low: int = 45      # bpm, below => CRITICAL
    hr_critical_high: int = 160    # bpm, above => CRITICAL
    hr_warning_low: int = 55       # bpm, below => WARNING
    hr_warning_high: int = 110     # bpm, above => WARNING
    spo2_critical_low: int = 92    # %, below => CRITICAL
    spo2_warning_high: int = 94    # %, <= this => WARNING (92..94)
    battery_warning_low: int = 20  # %, below => WARNING

    @classmethod
    def from_env(cls) -> "Thresholds":
        return cls(
            hr_critical_low=_get_int("HUB_HR_CRITICAL_LOW", 45),
            hr_critical_high=_get_int("HUB_HR_CRITICAL_HIGH", 160),
            hr_warning_low=_get_int("HUB_HR_WARNING_LOW", 55),
            hr_warning_high=_get_int("HUB_HR_WARNING_HIGH", 110),
            spo2_critical_low=_get_int("HUB_SPO2_CRITICAL_LOW", 92),
            spo2_warning_high=_get_int("HUB_SPO2_WARNING_HIGH", 94),
            battery_warning_low=_get_int("HUB_BATTERY_WARNING_LOW", 20),
        )


@dataclass(frozen=True)
class Config:
    # --- Database ------------------------------------------------------------
    db_path: str = field(default_factory=lambda: os.environ.get(
        "HUB_DB_PATH", "/var/lib/squad-hub/hub.db"))

    # --- MQTT broker ---------------------------------------------------------
    mqtt_host: str = field(default_factory=lambda: os.environ.get(
        "HUB_MQTT_HOST", "127.0.0.1"))
    mqtt_port: int = field(default_factory=lambda: _get_int("HUB_MQTT_PORT", 1883))
    mqtt_keepalive: int = field(default_factory=lambda: _get_int("HUB_MQTT_KEEPALIVE", 60))
    mqtt_client_id: str = field(default_factory=lambda: os.environ.get(
        "HUB_MQTT_CLIENT_ID", "squad-hub-410c"))
    mqtt_username: str | None = field(default_factory=lambda: os.environ.get("HUB_MQTT_USER") or None)
    mqtt_password: str | None = field(default_factory=lambda: os.environ.get("HUB_MQTT_PASS") or None)
    topic_prefix: str = field(default_factory=lambda: os.environ.get(
        "HUB_TOPIC_PREFIX", "tactical"))

    # --- Ingestion -----------------------------------------------------------
    ingest_bind: str = field(default_factory=lambda: os.environ.get("HUB_BIND", "127.0.0.1"))
    ingest_port: int = field(default_factory=lambda: _get_int("HUB_PORT", 5000))
    ingest_token: str | None = field(default_factory=lambda: os.environ.get("HUB_INGEST_TOKEN") or None)

    # --- Worker --------------------------------------------------------------
    batch_size: int = field(default_factory=lambda: _get_int("HUB_BATCH_SIZE", 50))
    publish_interval: float = field(default_factory=lambda: _get_float("HUB_PUBLISH_INTERVAL", 1.0))
    reconnect_delay: float = field(default_factory=lambda: _get_float("HUB_RECONNECT_DELAY", 5.0))
    max_backlog: int = field(default_factory=lambda: _get_int("HUB_MAX_BACKLOG", 100000))
    verbose: bool = field(default_factory=lambda: _get_bool("HUB_VERBOSE", False))

    thresholds: Thresholds = field(default_factory=Thresholds.from_env)

    @classmethod
    def load(cls) -> "Config":
        return cls()

    # --- Derived topic helpers ----------------------------------------------
    @property
    def status_topic(self) -> str:
        return f"{self.topic_prefix}/hub/status"

    def telemetry_topic(self, soldier_id: int) -> str:
        return f"{self.topic_prefix}/soldier/{soldier_id}/telemetry"

    def alerts_topic(self, soldier_id: int) -> str:
        return f"{self.topic_prefix}/soldier/{soldier_id}/alerts"
