/*
 * wifi_s2_node.ino - ESP32-S2-DevKitM-1 soldier-node transmitter (Wi-Fi + MQTT)
 *
 * Layer 3 of the Tactical IoHT pipeline (replaces the retired LoRa TX sketch):
 *
 *   sensorTask (MAX30102 or simulated)
 *        -> FreeRTOS queue
 *        -> linkTask: 10-byte payload -> AES-128-GCM frame (32 B)
 *                     -> 40-byte link packet -> MQTT mdp/<node>/vitals
 *
 * Priority frames (WARNING/CRITICAL) wait for the hub's application ACK on
 * mdp/<node>/ack, retry up to 3 times with jittered backoff; all attempts
 * stay inside the 10 s alert-latency budget. Routine frames are published
 * once at MQTT QoS 1 without an application ACK.
 *
 * Status: the broker holds a retained "online" on mdp/<node>/status and
 * publishes a retained "offline" (Last Will and Testament) if the node drops.
 *
 * Hardware / board:
 *   ESP32-S2-DevKitM-1 (2.4 GHz Wi-Fi only; no Bluetooth, no LoRa shield)
 *   Optional MAX30102 on I2C: SDA=GPIO8, SCL=GPIO9, INT=GPIO7 (3.3 V logic)
 *   Optional battery divider: 100k/100k from LiPo+ to GPIO1 (ADC1_CH0)
 *   Simulated vitals are enabled by default; no sensor wiring is required
 *   for the Wi-Fi/MQTT bench path.
 *
 * Arduino IDE:
 *   Board   : "ESP32S2 Dev Module" (Arduino-ESP32 core)
 *   Library : "MQTT" by Joel Gaehwiler (256dpi/arduino-mqtt)
 *
 * Before flashing, edit the configuration block below. Give each board a
 * unique NODE_ID and SOLDIER_ID. The bench PSK must match MDP_PSK_HEX on the
 * DragonBoard accumulator; do not ship this known key.
 */
#include <Arduino.h>
#include <WiFi.h>
#include <MQTT.h>
#include <Preferences.h>
#include <esp_system.h>
#include <string.h>
#include <mbedtls/cipher.h>
#include <mbedtls/gcm.h>

#include "../protocol.h"

/* ------------------------------------------------------------------ config */
static const char *WIFI_SSID = "YOUR_WIFI_SSID";       // 2.4 GHz, WPA2
static const char *WIFI_PASS = "YOUR_WIFI_PASSWORD";

static const char *MQTT_HOST = "192.168.1.50";       // DragonBoard 410c hub IP (set to your hub's static IP)
static const uint16_t MQTT_PORT = 1883;
static const char *MQTT_USER = "";                    // empty = anonymous bench broker
static const char *MQTT_PASS = "";

#define NODE_ID       "s2-node-1"   // unique MQTT node id (topic segment)
#define SOLDIER_ID    1             // 1..65535, encoded in the AEAD frame

// Bench PSK (must match MDP_PSK_HEX on the hub). Replace for production.
static const uint8_t PSK[16] = {
  0x00, 0x01, 0x02, 0x03, 0x04, 0x05, 0x06, 0x07,
  0x08, 0x09, 0x0a, 0x0b, 0x0c, 0x0d, 0x0e, 0x0f
};

#define SIMULATE_VITALS 0                     // 0 = read MAX30102 in readVitals()
static const uint32_t TELEMETRY_PERIOD_MS = 10000UL;  // lower (e.g. 5000) on bench
static const uint32_t ACK_TIMEOUT_MS = 1500UL;        // per priority attempt
static const uint8_t  MAX_ATTEMPTS = 3;
static const int      MQTT_BUFFER_SIZE = 512;         // > 40-byte payload + topic
static const int      SENSOR_TASK_STACK = 4096;
static const int      LINK_TASK_STACK = 12288;        // mbedtls GCM + MQTT + logs

#if !SIMULATE_VITALS
#include <Wire.h>
#include "MAX30105.h"       // SparkFun MAX3010x driver (works with MAX30102)
#include "spo2_algorithm.h" // Maxim heart-rate + SpO2 algorithm
#endif

/* ------------------------------------------------------------------- state */
struct VitalsSample {
  uint16_t soldier_id;
  uint32_t timestamp;
  uint8_t  hr_bpm;
  uint8_t  spo2_pct;
  uint8_t  battery_pct;
  uint8_t  alert_flag;    // 0=NORMAL, 1=WARNING, 2=CRITICAL
  bool     priority;
};

static QueueHandle_t vitalsQueue = nullptr;

static WiFiClient net;
static MQTTClient mqtt(MQTT_BUFFER_SIZE);

static char vitalsTopic[64];
static char ackTopic[64];
static char statusTopic[64];
static char mqttClientId[64];

static volatile bool ackReceived = false;
static volatile uint32_t lastAckSeq = 0;
static uint32_t lastMqttAttemptMs = 0;

static Preferences seqPrefs;
static bool seqPrefsReady = false;

/* --------------------------------------------------------------- utilities */
static void putU16LE(uint8_t *p, uint16_t v) {
  p[0] = (uint8_t)(v & 0xFFu);
  p[1] = (uint8_t)((v >> 8) & 0xFFu);
}

static void putU32LE(uint8_t *p, uint32_t v) {
  p[0] = (uint8_t)(v & 0xFFu);
  p[1] = (uint8_t)((v >> 8) & 0xFFu);
  p[2] = (uint8_t)((v >> 16) & 0xFFu);
  p[3] = (uint8_t)((v >> 24) & 0xFFu);
}

static uint32_t getU32LE(const uint8_t *p) {
  return (uint32_t)p[0]
       | ((uint32_t)p[1] << 8)
       | ((uint32_t)p[2] << 16)
       | ((uint32_t)p[3] << 24);
}

/* Jittered exponential backoff: base 40 ms, 2^attempt, +/-25% jitter. */
static uint32_t backoffMs(uint8_t attempt) {
  uint32_t base = 40u * (1u << attempt);
  uint32_t jitter = base / 4u;
  int32_t delta = (int32_t)(esp_random() % (2u * jitter + 1u)) - (int32_t)jitter;
  return (uint32_t)((int32_t)base + delta);
}

/* ------------------------------------------------------------ crypto (L2) */
/* Mirrors lora_aead.c / security.aead: header [soldier_id LE || seq LE] is
 * both the AAD and the prefix of the 12-byte nonce; nonce tail is zeros. */
static bool encryptFrame(uint16_t soldier_id, uint32_t seq,
                         const uint8_t plaintext[10],
                         uint8_t outFrame[WL_FRAME_LEN]) {
  uint8_t aad[6];
  uint8_t nonce[12] = {0};

  putU16LE(aad, soldier_id);
  putU32LE(aad + 2, seq);
  memcpy(nonce, aad, sizeof(aad));

  mbedtls_gcm_context gcm;
  mbedtls_gcm_init(&gcm);

  int ret = mbedtls_gcm_setkey(&gcm, MBEDTLS_CIPHER_ID_AES, PSK, 128);
  if (ret == 0) {
    ret = mbedtls_gcm_crypt_and_tag(
        &gcm, MBEDTLS_GCM_ENCRYPT, 10,
        nonce, sizeof(nonce), aad, sizeof(aad),
        plaintext, outFrame + 6, 16, outFrame + 16);
  }
  mbedtls_gcm_free(&gcm);

  if (ret != 0) {
    return false;
  }
  memcpy(outFrame, aad, sizeof(aad));   // cleartext header [0..5]
  return true;
}

/* Persistent monotonic 32-bit sequence in NVS; fail closed at UINT32_MAX. */
static bool allocateSeq(uint32_t &outSeq) {
  if (!seqPrefsReady) {
    if (!seqPrefs.begin("mdp-seq", false)) {
      Serial.println("[seq] Preferences begin failed");
      return false;
    }
    seqPrefsReady = true;
  }
  uint32_t last = seqPrefs.getUInt("seq", 0);
  if (last == UINT32_MAX) {
    return false;   // never reuse a nonce: rotate PSK and counter
  }
  uint32_t next = last + 1u;
  if (seqPrefs.putUInt("seq", next) != sizeof(uint32_t)) {
    return false;   // fail closed if persistence failed
  }
  outSeq = next;
  return true;
}

/* ----------------------------------------------------------- MQTT plumbing */
static void onMqttMessage(MQTTClient *client, char topic[], char bytes[], int length) {
  (void)client;
  if (length != (int)WL_PACKET_LEN || strcmp(topic, ackTopic) != 0) {
    return;
  }
  const uint8_t *p = (const uint8_t *)bytes;
  if (p[0] != WL_MAGIC || p[1] != WL_TYPE_ACK) {
    return;
  }
  lastAckSeq = getU32LE(p + 2);
  ackReceived = true;
}

static bool ensureMqttConnected() {
  if (mqtt.connected()) {
    return true;
  }
  if (WiFi.status() != WL_CONNECTED) {
    return false;
  }
  uint32_t now = millis();
  if (now - lastMqttAttemptMs < 2000UL) {
    return false;
  }
  lastMqttAttemptMs = now;

  bool ok;
  if (strlen(MQTT_USER) > 0) {
    ok = mqtt.connect(mqttClientId, MQTT_USER, MQTT_PASS);
  } else {
    ok = mqtt.connect(mqttClientId);
  }
  if (!ok) {
    Serial.printf("[MQTT] connect failed (rc=%d)\n", (int)mqtt.returnCode());
    return false;
  }

  mqtt.publish(statusTopic, "online", true, 1);
  mqtt.subscribe(ackTopic, 1);
  Serial.printf("[MQTT] connected as %s; online -> %s\n", mqttClientId, statusTopic);
  return true;
}

/* --------------------------------------------------------------- link (L3) */
static void buildPacket(uint8_t out[WL_PACKET_LEN], const uint8_t frame[WL_FRAME_LEN],
                        uint32_t seq, bool priority) {
  out[0] = WL_MAGIC;
  out[1] = WL_TYPE_DATA;
  putU32LE(out + 2, seq);
  out[6] = priority ? WL_FLAG_PRIORITY : 0x00;
  out[7] = 0x00;
  memcpy(out + WL_HEADER_LEN, frame, WL_FRAME_LEN);
}

/*
 * PUBLIC API (same contract as the Layer 1/2 integration hook):
 *   buf         : 32-byte already-encrypted AES-128-GCM frame
 *   len         : must be WL_FRAME_LEN (32)
 *   is_priority : true for WARNING/CRITICAL -> wait for app ACK, retry x3
 * Returns true when the frame was published (and ACKed for priority).
 * Must be called from linkTask (single owner of the MQTT client).
 */
bool send_encrypted_packet(const uint8_t *buf, size_t len, bool is_priority) {
  if (buf == nullptr || len != WL_FRAME_LEN || !mqtt.connected()) {
    return false;
  }

  uint32_t seq = getU32LE(buf + 2);
  uint8_t pkt[WL_PACKET_LEN];
  buildPacket(pkt, buf, seq, is_priority);

  if (!is_priority) {
    return mqtt.publish(vitalsTopic, (const char *)pkt, (int)WL_PACKET_LEN, false, 1);
  }

  for (uint8_t attempt = 0; attempt < MAX_ATTEMPTS; ++attempt) {
    ackReceived = false;
    lastAckSeq = 0;

    bool published = mqtt.publish(
        vitalsTopic, (const char *)pkt, (int)WL_PACKET_LEN, false, 1);
    if (published) {
      uint32_t t0 = millis();
      while (millis() - t0 < ACK_TIMEOUT_MS) {
        mqtt.loop();
        if (ackReceived && lastAckSeq == seq) {
          return true;
        }
        vTaskDelay(pdMS_TO_TICKS(10));
      }
    }

    if (attempt + 1 < MAX_ATTEMPTS) {
      vTaskDelay(pdMS_TO_TICKS(backoffMs(attempt)));
      ensureMqttConnected();   // broker may have dropped between attempts
    }
  }

  Serial.printf("[link] no app ACK for priority seq=%u after %u attempts\n",
                (unsigned)seq, (unsigned)MAX_ATTEMPTS);
  return false;
}

static void linkTask(void *arg) {
  (void)arg;

  Serial.printf("[WiFi] connecting to %s\n", WIFI_SSID);
  while (WiFi.status() != WL_CONNECTED) {
    Serial.print(".");
    vTaskDelay(pdMS_TO_TICKS(500));
  }
  Serial.printf("\n[WiFi] connected, IP %s\n", WiFi.localIP().toString().c_str());

  mqtt.begin(MQTT_HOST, MQTT_PORT, net);
  mqtt.setKeepAlive(30);
  mqtt.setCleanSession(true);
  mqtt.setTimeout(2000);
  mqtt.setWill(statusTopic, "offline", true, 1);
  mqtt.onMessageAdvanced(onMqttMessage);

  bool wifiWasUp = true;   // the connect loop above guarantees this
  for (;;) {
    // Log Wi-Fi transitions once, not every loop: a silent drop here is the
    // usual reason telemetry stops without any MQTT-side error.
    bool wifiUp = (WiFi.status() == WL_CONNECTED);
    if (wifiUp != wifiWasUp) {
      if (wifiUp) {
        Serial.printf("[WiFi] back up, IP %s, RSSI %d dBm\n",
                      WiFi.localIP().toString().c_str(), (int)WiFi.RSSI());
      } else {
        Serial.printf("[WiFi] down (status=%d); samples will be dropped\n",
                      (int)WiFi.status());
      }
      wifiWasUp = wifiUp;
    }

    ensureMqttConnected();
    mqtt.loop();

    VitalsSample s;
    if (xQueueReceive(vitalsQueue, &s, pdMS_TO_TICKS(20)) != pdTRUE) {
      continue;
    }
    if (!ensureMqttConnected()) {
      Serial.println("[link] MQTT offline; sample dropped");
      continue;
    }

    uint32_t seq = 0;
    if (!allocateSeq(seq)) {
      Serial.println("[link] sequence counter unavailable; refusing to send");
      continue;
    }

    uint8_t plaintext[10];
    putU16LE(plaintext + 0, s.soldier_id);
    putU32LE(plaintext + 2, s.timestamp);
    plaintext[6] = s.hr_bpm;
    plaintext[7] = s.spo2_pct;
    plaintext[8] = s.battery_pct;
    plaintext[9] = s.alert_flag;

    uint8_t frame[WL_FRAME_LEN];
    if (!encryptFrame(s.soldier_id, seq, plaintext, frame)) {
      Serial.println("[link] AES-GCM encrypt failed");
      continue;
    }
    Serial.printf("[frame] seq=%u ", (unsigned)seq);
    for (int i = 0; i < 10; i++) Serial.printf("%02x", plaintext[i]);
    Serial.print(" | ");
    for (int i = 0; i < WL_FRAME_LEN; i++) Serial.printf("%02x", frame[i]);
    Serial.println();

    bool sent = send_encrypted_packet(frame, sizeof(frame), s.priority);
    Serial.printf("[link] seq=%u hr=%u spo2=%u alert=%u priority=%d -> %s\n",
                  (unsigned)seq, (unsigned)s.hr_bpm, (unsigned)s.spo2_pct,
                  (unsigned)s.alert_flag, (int)s.priority, sent ? "OK" : "FAIL");
  }
}

/* ------------------------------------------------------------- sensor (L1) */
#if !SIMULATE_VITALS
/* ---- MAX30102 acquisition + Maxim SpO2 algorithm (ports src/) ------------
 * S2 wiring: SDA=GPIO8, SCL=GPIO9, INT unused (polled), 3.3 V logic.
 * Sampling: 100 sps ADC with 4x FIFO averaging -> 25 sps effective, Red+IR,
 *           411 us pulse, 4096 nA range.
 * Window  : 100 samples (4 s) with a 25-sample (1 s) hop -> algorithm 1x/s.
 * Filter  : median-of-3 on raw results + EMA, as in src/max30102_sensor.cpp.
 */
static const uint8_t  PIN_I2C_SDA          = 21;  // classic ESP32 DevKit default I2C
static const uint8_t  PIN_I2C_SCL          = 22;
static const uint8_t  PIN_BATTERY_ADC      = 1;
static const uint32_t I2C_CLK_HZ           = 400000;
static const uint8_t  MAX30102_I2C_ADDR    = 0x57;

static const int      PPG_BUFFER_SIZE      = 100;
static const int      PPG_HOP              = 25;
static const int      PPG_SAMPLE_RATE      = 100;
static const uint8_t  LED_POWER_LEVEL      = 0x24;
static const int      LED_PULSE_WIDTH      = 411;
static const int      ADC_RANGE            = 4096;
static const uint32_t IR_CONTACT_THRESHOLD = 15000;
static const float    EMA_ALPHA            = 0.35f;

static const uint16_t BATTERY_FULL_MV      = 4200;
static const uint16_t BATTERY_EMPTY_MV     = 3300;

/* Alert thresholds (mirror src/config.h). */
static const uint8_t  HR_ELEVATED_LIMIT    = 110;
static const uint8_t  HR_CRITICAL_LOW      = 45;
static const uint8_t  HR_CRITICAL_HIGH     = 160;
static const uint8_t  SPO2_WARN_LOW        = 92;
static const uint8_t  SPO2_WARN_HIGH       = 94;
static const uint8_t  SPO2_CRITICAL_LOW    = 92;
static const uint32_t HR_SUSTAINED_MS      = 12000UL;  // ~3 x 4 s PPG cycles

static MAX30105 sensor;

static uint32_t irBuffer[PPG_BUFFER_SIZE];
static uint32_t redBuffer[PPG_BUFFER_SIZE];
static int      sampleCount = 0;     // samples collected since boot
static int      hopCount    = 0;     // samples since last algorithm run

static uint8_t  lastHrRaw[3]   = {0, 0, 0};
static uint8_t  lastSpo2Raw[3] = {0, 0, 0};
static uint8_t  rawIndex       = 0;
static uint8_t  hrEma          = 0;
static uint8_t  spo2Ema        = 0;

static uint8_t  alertState      = 0;     // 0=NORMAL 1=WARNING 2=CRITICAL
static bool     elevatedActive  = false;
static uint32_t elevatedSinceMs = 0;

static uint8_t median3(uint8_t a, uint8_t b, uint8_t c) {
  if (a > b) { uint8_t t = a; a = b; b = t; }
  if (b > c) { uint8_t t = b; b = c; c = t; }
  if (a > b) { uint8_t t = a; a = b; b = t; }
  return b;
}

static uint8_t emaFilter(uint8_t prev, uint8_t sample) {
  if (prev == 0) return sample;
  float v = EMA_ALPHA * sample + (1.0f - EMA_ALPHA) * prev;
  if (v < 0.0f)   v = 0.0f;
  if (v > 255.0f) v = 255.0f;
  return (uint8_t)(v + 0.5f);
}

static bool sensorBegin() {
  Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL, I2C_CLK_HZ);
  if (!sensor.begin(Wire, I2C_SPEED_FAST, MAX30102_I2C_ADDR)) {
    Serial.println("[MAX30102] not found at 0x57 - check wiring/power");
    return false;
  }
  sensor.setup(LED_POWER_LEVEL, 4, 2, PPG_SAMPLE_RATE, LED_PULSE_WIDTH, ADC_RANGE);
  sensor.setPulseAmplitudeGreen(0);   // Red+IR only
  Serial.println("[MAX30102] initialised");
  return true;
}

static uint8_t readBatteryPct() {
  int32_t pin_mv = analogReadMilliVolts(PIN_BATTERY_ADC);   // calibrated
  if (pin_mv < 0) pin_mv = 0;
  uint32_t pack_mv = (uint32_t)pin_mv * 2u;                 // undo 100k/100k divider
  if (pack_mv >= BATTERY_FULL_MV)  return 100;
  if (pack_mv <= BATTERY_EMPTY_MV) return 0;
  return (uint8_t)((pack_mv - BATTERY_EMPTY_MV) * 100u /
                   (BATTERY_FULL_MV - BATTERY_EMPTY_MV));
}

/*
 * Drain the FIFO into the sliding window. Returns true when a fresh window has
 * been evaluated and a valid, filtered reading is available. Uncovered samples
 * are fed as zeros (hidden skin-contact detection); a result is only accepted
 * while the latest sample is worn.
 */
static bool sensorPoll(uint8_t &hrOut, uint8_t &spo2Out) {
  sensor.check();
  bool evaluated = false;

  while (sensor.available()) {
    uint32_t red = sensor.getFIFORed();
    uint32_t ir  = sensor.getFIFOIR();
    sensor.nextSample();

    bool worn = (ir >= IR_CONTACT_THRESHOLD);
    uint32_t storedIr  = worn ? ir  : 0;
    uint32_t storedRed = worn ? red : 0;

    if (sampleCount < PPG_BUFFER_SIZE) {
      irBuffer[sampleCount]  = storedIr;
      redBuffer[sampleCount] = storedRed;
      sampleCount++;
    } else {
      memmove(irBuffer,  irBuffer  + 1, (PPG_BUFFER_SIZE - 1) * sizeof(uint32_t));
      memmove(redBuffer, redBuffer + 1, (PPG_BUFFER_SIZE - 1) * sizeof(uint32_t));
      irBuffer[PPG_BUFFER_SIZE - 1]  = storedIr;
      redBuffer[PPG_BUFFER_SIZE - 1] = storedRed;
    }

    if (sampleCount >= PPG_BUFFER_SIZE && ++hopCount >= PPG_HOP) {
      hopCount = 0;
      int32_t spo2 = -999, hr = -999;
      int8_t  spo2Valid = 0, hrValid = 0;
      maxim_heart_rate_and_oxygen_saturation(
          irBuffer, PPG_BUFFER_SIZE, redBuffer,
          &spo2, &spo2Valid, &hr, &hrValid);

      if (worn && hrValid && hr > 0 && hr <= 255 &&
          spo2Valid && spo2 >= 50 && spo2 <= 100) {
        lastHrRaw[rawIndex]   = (uint8_t)hr;
        lastSpo2Raw[rawIndex] = (uint8_t)spo2;
        rawIndex = (uint8_t)((rawIndex + 1) % 3);

        uint8_t hrMed   = median3(lastHrRaw[0],   lastHrRaw[1],   lastHrRaw[2]);
        uint8_t spo2Med = median3(lastSpo2Raw[0], lastSpo2Raw[1], lastSpo2Raw[2]);
        hrEma   = emaFilter(hrEma,   hrMed);
        spo2Ema = emaFilter(spo2Ema, spo2Med);
        evaluated = true;
      }
    }
  }

  if (evaluated) { hrOut = hrEma; spo2Out = spo2Ema; }
  return evaluated;
}

/*
 * Classify filtered vitals into NORMAL/WARNING/CRITICAL (mirrors
 * src/vitals_state_machine.cpp). "Sustained elevated HR" is time-based so it
 * does not depend on how often the algorithm runs. Sets `escalated` when the
 * severity increases on this call.
 */
static uint8_t classifyAlert(uint8_t hr, uint8_t spo2, bool &escalated) {
  uint8_t next = 0;   // NORMAL
  uint8_t prev = alertState;

  if (hr < HR_CRITICAL_LOW || hr > HR_CRITICAL_HIGH || spo2 < SPO2_CRITICAL_LOW) {
    next = 2;   // CRITICAL
    elevatedActive = false;
  } else {
    bool elevated = (hr > HR_ELEVATED_LIMIT);
    if (elevated) {
      if (!elevatedActive) { elevatedActive = true; elevatedSinceMs = millis(); }
    } else {
      elevatedActive = false;
    }
    bool hrSustained = elevatedActive &&
                       (millis() - elevatedSinceMs >= HR_SUSTAINED_MS);
    bool spo2Warn = (spo2 >= SPO2_WARN_LOW && spo2 <= SPO2_WARN_HIGH);
    if (hrSustained || spo2Warn) next = 1;   // WARNING
  }

  escalated = (next > alertState);
  alertState = next;
  if (next != prev) {
    Serial.printf("[alert] %u -> %u (hr=%u spo2=%u)\n",
                  (unsigned)prev, (unsigned)next,
                  (unsigned)hr, (unsigned)spo2);
  }
  return alertState;
}
#endif  /* !SIMULATE_VITALS */

static void sensorTask(void *arg) {
  (void)arg;
#if SIMULATE_VITALS
  uint32_t index = 0;
#endif
  // Start "already due" so the first sample is emitted right after boot.
  TickType_t lastSend = xTaskGetTickCount() - pdMS_TO_TICKS(TELEMETRY_PERIOD_MS);

#if !SIMULATE_VITALS
  bool sensorReady = sensorBegin();
  if (!sensorReady) {
    Serial.println("[sensor] MAX30102 init failed; sending CRITICAL keepalives");
  }
  uint8_t hr = 0, spo2 = 0;
  bool haveReading = false;
#endif

  for (;;) {
    bool periodDue = (xTaskGetTickCount() - lastSend) >= pdMS_TO_TICKS(TELEMETRY_PERIOD_MS);

#if SIMULATE_VITALS
    if (!periodDue) {
      vTaskDelay(pdMS_TO_TICKS(50));
      continue;
    }

    VitalsSample s;
    s.soldier_id = SOLDIER_ID;
    // Positive uptime seconds (bench clock). Replace with epoch once the node
    // has an RTC/NTP source; the hub validation only requires a positive value.
    s.timestamp = (millis() / 1000UL) + 1UL;

    // Cycle NORMAL, WARNING, NORMAL, CRITICAL to exercise both send paths.
    uint8_t phase = (uint8_t)(index % 4u);
    index++;
    if (phase == 3u) {
      s.hr_bpm = 168; s.spo2_pct = 90; s.battery_pct = 87; s.alert_flag = 2;
    } else if (phase == 1u) {
      s.hr_bpm = 118; s.spo2_pct = 93; s.battery_pct = 87; s.alert_flag = 1;
    } else {
      s.hr_bpm = 74; s.spo2_pct = 98; s.battery_pct = 87; s.alert_flag = 0;
    }
    s.priority = (s.alert_flag != 0);

    if (xQueueSend(vitalsQueue, &s, 0) != pdTRUE) {
      Serial.println("[sensor] queue full; sample dropped");
    }
    lastSend = xTaskGetTickCount();
#else
    // Continuously drain the FIFO; classify once per evaluated window.
    bool escalated = false;
    if (sensorReady) {
      uint8_t h, s2;
      if (sensorPoll(h, s2)) {
        hr = h;
        spo2 = s2;
        haveReading = true;
        classifyAlert(hr, spo2, escalated);
      }
    }

    bool emit = periodDue || escalated;
    if (!emit || (sensorReady && !haveReading)) {
      // Throttled hint: on the bench this is almost always "finger off the
      // sensor" and is otherwise invisible (no MQTT traffic at all).
      static uint32_t lastNoReadLogMs = 0;
      if (sensorReady && periodDue &&
          (millis() - lastNoReadLogMs >= 30000UL)) {
        lastNoReadLogMs = millis();
        Serial.println("[sensor] no valid PPG reading yet (finger off?)");
      }
      vTaskDelay(pdMS_TO_TICKS(5));
      continue;
    }

    VitalsSample s;
    s.soldier_id = SOLDIER_ID;
    s.timestamp = (millis() / 1000UL) + 1UL;
    s.battery_pct = readBatteryPct();
    if (!sensorReady) {
      // Sensor missing: report CRITICAL so the hub sees a fault, not silence.
      s.hr_bpm = 0; s.spo2_pct = 0;
      s.alert_flag = 2; s.priority = true;
    } else {
      s.hr_bpm = hr; s.spo2_pct = spo2;
      s.alert_flag = alertState;
      s.priority = escalated;
    }

    if (xQueueSend(vitalsQueue, &s, 0) != pdTRUE) {
      Serial.println("[sensor] queue full; sample dropped");
    }
    lastSend = xTaskGetTickCount();
#endif
  }
}

/* ------------------------------------------------------------------ Arduino */
void setup() {
  Serial.begin(115200);
  delay(300);

  snprintf(vitalsTopic, sizeof(vitalsTopic), "%s/%s/vitals", WL_TOPIC_PREFIX, NODE_ID);
  snprintf(ackTopic, sizeof(ackTopic), "%s/%s/ack", WL_TOPIC_PREFIX, NODE_ID);
  snprintf(statusTopic, sizeof(statusTopic), "%s/%s/status", WL_TOPIC_PREFIX, NODE_ID);
  snprintf(mqttClientId, sizeof(mqttClientId), "mdp-node-%s", NODE_ID);

#if !SIMULATE_VITALS
  // Battery divider: 100k/100k from the pack to GPIO1 (ADC1_CH0 on the S2).
  // 11 dB attenuation covers the ~2.1 V divider output; analogReadMilliVolts()
  // applies the core's calibration.
  pinMode(PIN_BATTERY_ADC, INPUT);
  analogSetPinAttenuation(PIN_BATTERY_ADC, ADC_11db);
#endif

  vitalsQueue = xQueueCreate(8, sizeof(VitalsSample));
  if (vitalsQueue == nullptr) {
    Serial.println("[FATAL] vitals queue allocation failed");
    while (true) { delay(1000); }
  }

  WiFi.mode(WIFI_STA);
  WiFi.setAutoReconnect(true);
  WiFi.begin(WIFI_SSID, WIFI_PASS);

  Serial.printf("\n[BOOT] node=%s soldier=%u broker=%s:%u\n",
                NODE_ID, (unsigned)SOLDIER_ID, MQTT_HOST, (unsigned)MQTT_PORT);
  {
    uint8_t kat_pt[10] = {0x01,0x00,0x15,0x00,0x00,0x00,74,98,100,0};
    uint8_t kat_frame[32];
    if (encryptFrame(1, 21, kat_pt, kat_frame)) {
      Serial.print("[GCM-KAT] ");
      for (int i = 0; i < 32; i++) Serial.printf("%02x", kat_frame[i]);
      Serial.println();
    }
  }

  xTaskCreate(sensorTask, "sensor", SENSOR_TASK_STACK, nullptr, 1, nullptr);
  xTaskCreate(linkTask, "link", LINK_TASK_STACK, nullptr, 2, nullptr);
}

void loop() {
  // Work runs in the FreeRTOS tasks above; the Arduino loop task just idles.
  vTaskDelay(pdMS_TO_TICKS(1000));
}
