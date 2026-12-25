# ADR-003 — ACK Only After Verification and Durable Spooling

## Status
Accepted. Amended: the ACK follows a durable outbox write (not the Hub `POST`),
replay state is committed **after** the spool write (not before), and permanent
Hub rejections are dead-lettered.

## Context
Priority ACKing before GCM verification lets spoofed packets suppress
retransmission and waste bandwidth/airtime.

A second failure mode appeared after the Wi-Fi pivot: `FrameVerifier` originally
advanced per-soldier replay state as soon as a frame authenticated. If the
accumulator then failed before the reading reached the Hub, the reading was
unrecoverable: a node retry looked like an *authentic replay* and was ACKed
without being dispatched.

## Decision
The DragonBoard accumulator processes a data frame in this order:

1. **Verify** the 32-byte AES-128-GCM frame and do a **read-only** replay check
   (`FrameVerifier.verify_for_ack(..., advance=False)`).
2. **Spool** a fresh, authenticated reading to the SQLite outbox
   (`synchronous=FULL`, WAL).
3. **Commit** replay state (`FrameVerifier.commit_seq`) after the spool write.
4. **ACK** a priority frame on `mdp/<node_id>/ack` (or ACK an authentic replay
   to stop retransmission without dispatching it).

The ACK therefore means "verified, durably accepted for delivery", not
"already stored by the Hub". A tampered or malformed frame gets no ACK and
never advances replay state.

A background flusher POSTs spooled readings to the Hub in FIFO order:

- **Transient or configuration-wide failures** (unreachable, timeout, 5xx,
  401/403/404) mark the attempt, keep the row queued, and stop the FIFO until
  the condition clears.
- **Permanent reading-specific rejections** (HTTP 400/413/422) move the row to
  `outbox_dead` with the Hub's error text so one bad reading cannot block
  everything behind it. Dead rows stay on disk for inspection and manual
  recovery.
- **HTTP 200** (including an idempotent duplicate) removes the row from the
  outbox. The Hub deduplicates on `(soldier_id, seq_num)`: at-least-once
  delivery becomes exactly-once **storage**. Delivery to MQTT subscribers is
  still at-least-once, because QoS 1 can repeat a published message.

## Consequences
- Forged/tampered frames receive no ACK and cannot poison replay state.
- Crash ordering is lossless:
  - crash **before** the spool write: `last_seq` is unadvanced, so the node
    retry is accepted as fresh;
  - crash **after** the spool write: the reading is on disk and the flusher
    delivers it; any retry is deduplicated by the outbox and the Hub.
- A Hub outage, accumulator crash, or reboot does not lose an ACKed reading.
- An authentic retransmission after ACK loss is ACKed without duplicate
  dispatch or replay-state advance.
- MQTT QoS 1 `PUBACK` is not an application ACK: it only proves broker receipt.
- ACK latency depends only on GCM verification plus one local SQLite commit
  (no Hub round trip).
- Storage has two durable stages (outbox then Hub `readings`), so the outbox
  must be included in backup and health checks. The Hub `/health` endpoint
  reports only the Hub backlog; the outbox is inspected via SQL (see RUNBOOK)
  and logs a stuck-backlog warning when its oldest row exceeds
  `outbox_warn_age_s`.
- The outbox is not hard-capped by default; it grows while the Hub is down.
- A permanently invalid reading is retained in `outbox_dead`, not silently
  discarded and not retried forever.
- The bench broker is anonymous and the ACK packet is unauthenticated: anyone
  on the hotspot can publish fake `tactical/#` telemetry or fake
  `mdp/<node>/ack` packets. Accepted as a bench-only assumption; production
  needs broker auth/TLS and an authenticated ACK design (open item).

## Alternatives considered
- **ACK-first** (previous radio design): low latency but insecure.
- **ACK only after the Hub POST returns 200**: preserves the old wording, but
  makes the ACK hostage to a 2 s HTTP timeout and still loses the reading if
  the accumulator dies between acceptance and storage.
- **Advancing replay state at authentication, then spooling** (first outbox
  implementation): left a millisecond crash window where replay state named a
  reading that was never stored. Ordering spool-before-commit removes that
  window without needing a cross-database transaction.
- **Two-phase verifier commit after the POST succeeds**: more state to track
  and lets stale frames race the update; the durable outbox is simpler.
- **Dead-lettering every non-200**: would discard valid readings during a token
  misconfiguration; only reading-specific 4xx are dead-lettered.
