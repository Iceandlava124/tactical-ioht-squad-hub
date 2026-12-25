"""Layer 3 — Wi-Fi/MQTT link (ESP32-S2 node and DragonBoard 410c accumulator).

The link transports the same 40-byte frame used across the pipeline:

    [0]      0xA5 magic
    [1]      type (0x01 DATA / 0x02 ACK)
    [2..5]   sequence (uint32 LE, matches AES-GCM seq_num)
    [6..7]   flags (bit 0 = priority)
    [8..39]  32-byte AES-128-GCM frame from Layer 2

Definitions live in two authoritative mirrors: ``protocol.h`` (C firmware)
and ``protocol.py`` (Python accumulator/tests). The 40-byte packet is the
binary payload of MQTT topic ``mdp/<node_id>/vitals``; application ACKs go
to ``mdp/<node_id>/ack``. Layer 2 encryption stays end-to-end above the
broker, so the MQTT broker only routes ciphertext.
"""
