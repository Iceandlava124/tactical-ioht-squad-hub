#!/usr/bin/env python3
"""Lightweight Hub status web page (stdlib only) for DragonBoard 410c."""
import html
import os
import sqlite3
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

DB_DIR = "/var/lib/squad-hub"
PORT = 8080


def sh(cmd):
    try:
        return subprocess.check_output(cmd, shell=True, stderr=subprocess.DEVNULL, text=True).strip()
    except Exception:
        return "n/a"


def table_count(path, table):
    try:
        if not os.path.exists(path):
            return "missing"
        con = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        cur = con.execute(f"SELECT count(*) FROM {table}")
        n = cur.fetchone()[0]
        con.close()
        return str(n)
    except Exception as e:
        return f"err: {type(e).__name__}"


def build_page():
    rows = [
        ("Hostname", sh("hostname")),
        ("Kernel", sh("uname -r")),
        ("Uptime", sh("uptime -p")),
        ("Wi-Fi IP", sh("ip -4 addr show wlan0 | awk '/inet /{print $2}'")),
        ("Mosquitto", sh("systemctl is-active mosquitto.service")),
        ("HDMI console", sh("systemctl is-active hdmi-vt.service")),
        ("Web terminal", sh("systemctl is-active ttyd.service")),
        ("Hub DB (soldiers)", table_count(f"{DB_DIR}/hub.db", "soldiers")),
        ("Hub DB (telemetry)", table_count(f"{DB_DIR}/hub.db", "telemetry")),
        ("Hub DB (alerts)", table_count(f"{DB_DIR}/hub.db", "alerts")),
        ("Replay state", table_count(f"{DB_DIR}/telemetry_state.sqlite3", "last_seq")),
        ("Outbox pending", table_count(f"{DB_DIR}/telemetry_outbox.sqlite3", "outbox")),
        ("Outbox dead", table_count(f"{DB_DIR}/telemetry_outbox.sqlite3", "outbox_dead")),
    ]
    body = "\n".join(
        f"<tr><th>{html.escape(k)}</th><td>{html.escape(str(v))}</td></tr>" for k, v in rows
    )
    return f"""<!doctype html>
<html><head><meta charset="utf-8"><title>Tactical IoHT Hub — DragonBoard 410c</title>
<meta http-equiv="refresh" content="15">
<style>
body{{font-family:system-ui,sans-serif;background:#101820;color:#e6edf3;margin:2rem}}
h1{{color:#58a6ff}} table{{border-collapse:collapse;min-width:480px}}
th,td{{border:1px solid #30363d;padding:.5rem .8rem;text-align:left}}
th{{background:#161b22;width:220px}} a{{color:#58a6ff}}
</style></head><body>
<h1>Tactical IoHT Hub — DragonBoard 410c</h1>
<table>{body}</table>
<p><a href="http://<board-ip>:7681">Linux Web Terminal (ttyd)</a> ·
<a href="http://localhost:5173">Dashboard (on laptop)</a> ·
MQTT: <code>&lt;board-ip&gt;:1883</code> / WS <code>ws://&lt;board-ip&gt;:9001/mqtt</code></p>
<p><small>Auto-refreshes every 15s</small></p>
</body></html>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        data = build_page().encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
