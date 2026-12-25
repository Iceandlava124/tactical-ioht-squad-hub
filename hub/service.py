"""Service entry point: ``python -m hub.service``.

Wires configuration, schema, store, MQTT worker, and HTTP ingestion together.
The MQTT worker runs in a daemon thread; SIGTERM (from systemd) stops ingestion
cleanly so the last SQLite transaction is committed before exit.
"""
from __future__ import annotations

import logging
import signal
import sys
import threading

from . import schema
from .config import Config
from .ingest import make_server
from .mqtt_worker import MQTTWorker
from .store import Store

log = logging.getLogger("hub")


def main() -> int:
    config = Config.load()
    logging.basicConfig(
        level=logging.DEBUG if config.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    )

    schema.initialize(config.db_path)
    store = Store(config.db_path, config.thresholds)
    worker = MQTTWorker(config, store)

    worker_thread = threading.Thread(
        target=worker.run_forever, name="mqtt-forwarder", daemon=True
    )
    worker_thread.start()

    httpd = make_server(config, store)
    log.info("db=%s (ingest auth %s)", config.db_path,
             "on" if config.ingest_token else "off")
    log.info("ingestion listening on %s:%d", config.ingest_bind, config.ingest_port)
    log.info("publishing to %s:%d, backlog=%d",
             config.mqtt_host, config.mqtt_port, worker.backlog)

    def shutdown(signum, frame) -> None:
        log.info("signal %d received, shutting down", signum)
        # Calling shutdown from a signal handler while serve_forever runs in the
        # main thread would deadlock, so do it from a helper thread.
        threading.Thread(target=httpd.shutdown, daemon=True).start()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)

    try:
        httpd.serve_forever(poll_interval=0.5)
    finally:
        httpd.server_close()
        worker.stop()
        store.close()
        log.info("stopped")
    return 0


if __name__ == "__main__":
    sys.exit(main())
