# ADR-002 — SQLite Store-and-Forward on the Hub

## Status
Accepted.

## Context
The laptop/Mosquitto broker may disconnect for minutes or hours. Telemetry must not be lost at ingestion.

## Decision
Persist every valid reading before MQTT publishing, set `synced=0`, and flip to `synced=1` only after paho `on_publish` acknowledges QoS 1 delivery. Replay unsynced rows by increasing database ID/time order.

This is the Hub-side half of a two-stage durable path: the accumulator's outbox (see ADR-003) guarantees delivery *into* the Hub, and this store guarantees delivery *out of* the Hub to the broker. `(soldier_id, seq_num)` is unique so an outbox retry cannot duplicate a row.

## Consequences
- Simple, local, durable queue with no external broker dependency.
- WAL permits concurrent ingestion and forwarding.
- Backlog grows if broker is offline; bounded retention prevents disk exhaustion.

## Alternatives considered
- In-memory queue: fastest but loses data on reboot.
- External broker-side queue: requires broker/network availability and extra infrastructure.
