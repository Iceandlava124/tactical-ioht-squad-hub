"""Wire-format and topic helpers for the Wi-Fi/MQTT link (Layer 3).

Mirrors ``protocol.h`` for the 40-byte packet:

    [0]      magic 0xA5
    [1]      type  (0x01 DATA / 0x02 ACK)
    [2..5]   seq   uint32 LE (matches AEAD seq_num)
    [6..7]   flags uint16 LE (bit 0 = priority)
    [8..39]  32-byte AES-128-GCM frame

The packet is the binary MQTT payload of ``mdp/<node_id>/vitals``. An
application-level ACK (a 40-byte ACK packet) is published to
``mdp/<node_id>/ack``. MQTT itself handles delivery semantics, not secrecy:
Layer 2 AES-GCM stays end-to-end above the broker.
"""
from __future__ import annotations

import struct

MAGIC = 0xA5
FRAME_LEN = 32
HEADER_LEN = 8
PACKET_LEN = HEADER_LEN + FRAME_LEN  # 40

TYPE_DATA = 0x01
TYPE_ACK = 0x02
FLAG_PRIORITY = 0x01

TOPIC_PREFIX = "mdp"
VITALS_TOPIC_FILTER = f"{TOPIC_PREFIX}/+/vitals"
STATUS_ONLINE = "online"
STATUS_OFFLINE = "offline"

ALERT_LATENCY_BUDGET_MS = 10000


def build_packet(frame: bytes, seq: int, priority: bool,
                 kind: int = TYPE_DATA) -> bytes:
    """Build a 40-byte link packet from a 32-byte encrypted frame."""
    if len(frame) != FRAME_LEN:
        raise ValueError(f"frame must be {FRAME_LEN} bytes, got {len(frame)}")
    flags = FLAG_PRIORITY if priority else 0x00
    return struct.pack("<BBIH", MAGIC, kind, seq & 0xFFFFFFFF, flags) + frame


def build_ack(seq: int) -> bytes:
    """Build a 40-byte application ACK packet for ``seq``."""
    return build_packet(b"\x00" * FRAME_LEN, seq, False, kind=TYPE_ACK)


def parse_packet(pkt: bytes) -> tuple[int, int, int, bytes] | None:
    """Validate and split a link packet.

    Returns (type, seq, flags, frame) or None if structurally invalid.
    """
    if len(pkt) != PACKET_LEN or pkt[0] != MAGIC:
        return None
    kind = pkt[1]
    seq = struct.unpack_from("<I", pkt, 2)[0]
    flags = struct.unpack_from("<H", pkt, 6)[0]
    if kind not in (TYPE_DATA, TYPE_ACK):
        return None
    return kind, seq, flags, pkt[HEADER_LEN:]


def parse_ack(pkt: bytes) -> int | None:
    """Return the acknowledged sequence for a valid ACK packet, else None."""
    parsed = parse_packet(pkt)
    if parsed is None:
        return None
    kind, seq, _flags, _frame = parsed
    return seq if kind == TYPE_ACK else None


def vitals_topic(node_id: str) -> str:
    return f"{TOPIC_PREFIX}/{node_id}/vitals"


def ack_topic(node_id: str) -> str:
    return f"{TOPIC_PREFIX}/{node_id}/ack"


def status_topic(node_id: str) -> str:
    return f"{TOPIC_PREFIX}/{node_id}/status"


def node_from_vitals_topic(topic: str) -> str | None:
    """Extract ``<node_id>`` from ``mdp/<node_id>/vitals``, else None."""
    parts = topic.split("/")
    if len(parts) == 3 and parts[0] == TOPIC_PREFIX and parts[1] and parts[2] == "vitals":
        return parts[1]
    return None
