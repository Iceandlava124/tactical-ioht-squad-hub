"""Lightweight ingestion endpoint (stdlib only, no web framework).

Accepts decrypted packets over HTTP POST /ingest as JSON.  A plain
``ThreadingHTTPServer`` keeps the process small (~15 MB RSS) on the 410c.  If a
Unix-socket or UDP datagram feed is preferred, ``validate()`` and ``Store`` are
framework-agnostic and can be reused directly.
"""
from __future__ import annotations

import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

from .config import Config
from .store import Store
from .validation import ValidationError, validate

log = logging.getLogger("hub.ingest")


class IngestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    # Injected by make_server().
    store: Store
    config: Config

    def _send(self, status: int, body: dict[str, Any]) -> None:
        raw = json.dumps(body).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Connection", "close")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            n = self.store.count_unsynced()
            self._send(200, {"status": "ok", "backlog": n})
        else:
            self._send(404, {"error": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/ingest":
            self._send(404, {"error": "not found"})
            return

        # Optional shared-secret auth between Wi-Fi accumulator and hub.
        token = self.config.ingest_token
        if token and self.headers.get("X-Auth-Token") != token:
            self._send(401, {"error": "unauthorized"})
            return

        try:
            length = int(self.headers.get("Content-Length", 0))
        except ValueError:
            self._send(400, {"error": "bad Content-Length"})
            return
        if length <= 0 or length > 64 * 1024:
            self._send(413, {"error": "invalid body size"})
            return

        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw)
            if not isinstance(payload, dict):
                raise ValidationError("body must be a JSON object")
            reading = validate(payload)
        except (json.JSONDecodeError, ValidationError) as exc:
            log.warning("rejected packet from %s: %s",
                        self.client_address[0], exc)
            self._send(422, {"status": "rejected", "error": str(exc)})
            return

        try:
            row_id = self.store.insert(reading)
        except Exception:
            # Keep the process alive: the accumulator still holds the reading
            # in its outbox and will retry. Log the full traceback.
            log.exception("storage failure soldier=%s seq=%s",
                          reading.soldier_id, reading.seq_num)
            self._send(500, {"status": "error", "error": "storage failure"})
            return

        log.info("ingest soldier=%d seq=%s ts=%d hr=%.0f spo2=%.0f "
                 "alert=%d -> row=%d",
                 reading.soldier_id, reading.seq_num, reading.timestamp,
                 reading.hr_bpm, reading.spo2_pct, reading.alert_flag, row_id)
        self._send(200, {"status": "accepted", "id": row_id})

    def log_message(self, fmt: str, *args: Any) -> None:
        if self.config.verbose:
            super().log_message(fmt, *args)


def make_server(config: Config, store: Store) -> ThreadingHTTPServer:
    handler = type(
        "ConfiguredIngestHandler",
        (IngestHandler,),
        {"store": store, "config": config},
    )
    return ThreadingHTTPServer((config.ingest_bind, config.ingest_port), handler)
