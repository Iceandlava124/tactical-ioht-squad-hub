/*
 * protocol.h - shared wire format for the soldier-node <-> hub Wi-Fi link.
 *
 * Layer 3 transports exactly 32-byte encrypted frames produced by Layer 2.
 * A small, unencrypted framing prefix carries the type/sequence so the hub
 * can drop or ACK priority frames consistently and the node can match ACKs
 * to the frame it sent.
 *
 * The 40-byte packet is carried as the binary payload of MQTT topics:
 *   DATA : mdp/<node_id>/vitals   (QoS 1, not retained)
 *   ACK  : mdp/<node_id>/ack      (QoS 1, not retained)
 *
 * Layout (40 bytes total):
 *   [0]      magic/version  = 0xA5
 *   [1]      type           = WL_TYPE_DATA | WL_TYPE_ACK
 *   [2..5]   sequence       (uint32 LE, matches AES-GCM seq_num)
 *   [6]      flags          (bit 0 = priority)
 *   [7]      reserved       = 0
 *   [8..39]  32-byte encrypted frame
 *
 * There is no hardware CRC in this layer: TCP/MQTT handles transport
 * integrity, while the AES-GCM tag (Layer 2) remains the end-to-end
 * authentication check.
 */
#ifndef WIFI_LINK_PROTOCOL_H
#define WIFI_LINK_PROTOCOL_H

#include <stddef.h>
#include <stdint.h>

#define WL_FRAME_LEN      32u
#define WL_HEADER_LEN     8u
#define WL_PACKET_LEN     (WL_HEADER_LEN + WL_FRAME_LEN)  /* 40 */
#define WL_MAGIC          0xA5u

/* Frame type in byte [1]. */
#define WL_TYPE_DATA      0x01u
#define WL_TYPE_ACK       0x02u

/* Bit in flags byte [6]. */
#define WL_FLAG_PRIORITY  0x01u

/* MQTT topic namespace owned by the soldier-node link. */
#define WL_TOPIC_PREFIX   "mdp"

/* Maximum end-to-end alert latency budget (ms), including ACK round trip. */
#define WL_ALERT_LATENCY_BUDGET_MS 10000u

#endif /* WIFI_LINK_PROTOCOL_H */
