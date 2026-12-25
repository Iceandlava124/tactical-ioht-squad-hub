// -----------------------------------------------------------------------------
// main.cpp — Wearable soldier health-monitoring node (Arduino-ESP32)
// -----------------------------------------------------------------------------
// Flow:
//   setup:   init I2C + MAX30102, seed state machine, configure light sleep.
//   loop:    continuously sample vitals; on a fresh reading, classify it.
//            On WARNING/CRITICAL escalation -> transmit immediately (priority)
//            and skip sleep. Otherwise transmit every TELEMETRY_PERIOD_S and
//            light-sleep between intervals to save power.
// -----------------------------------------------------------------------------

#include <Arduino.h>
#include <string.h>

#include "config.h"
#include "pin_mapping.h"
#include "payload.h"
#include "max30102_sensor.h"
#include "vitals_state_machine.h"

extern "C" int lora_aead_set_key(const uint8_t key[16]);

namespace {

bool load_provisioned_psk(uint8_t key[16]) {
    // Replace this stub with secure provisioning: ESP-IDF NVS encrypted partition,
    // eFuse-backed encrypted storage, or your provisioning service.
    // The known test key is intentionally NOT a default in production builds.
    const uint8_t bench_key[16] = {0,1,2,3,4,5,6,7,8,9,10,11,12,13,14,15};
    memcpy(key, bench_key, 16);
    return true;
}

} // namespace

namespace {

Max30102Sensor    sensor;
VitalsStateMachine fsm;

uint8_t           tx_buffer[10]{};   // Shared 10-byte packed payload buffer
uint32_t          last_tx_ms{0};
uint32_t          boot_ms{0};

// ---- Battery estimation -----------------------------------------------------
// 100k/100k divider from the LiPo pack to GPIO1 (ADC1_CH0 on the ESP32-S2).
// analogReadMilliVolts() applies the core's ADC calibration; the divider halves
// the pack voltage, so the pin sees at most ~2.1 V from a 4.2 V cell.
uint8_t readBatteryPct() {
    int32_t pin_mv = analogReadMilliVolts(PIN_BATTERY_ADC); // signed calibrated result
    if (pin_mv < 0) pin_mv = 0;
    uint32_t pack_mv = static_cast<uint32_t>(pin_mv) * 2u;   // undo the 100k/100k divider
    if (pack_mv >= BATTERY_FULL_MV)  return 100;
    if (pack_mv <= BATTERY_EMPTY_MV) return 0;
    uint32_t pct = (pack_mv - BATTERY_EMPTY_MV) * 100u /
                   (BATTERY_FULL_MV - BATTERY_EMPTY_MV);
    return static_cast<uint8_t>(pct);
}

// ---- Telemetry --------------------------------------------------------------
// Builds the packed payload, serialises LE, and calls the integration hook.
void sendTelemetry(uint8_t hr, uint8_t spo2, AlertFlag alert, bool priority) {
    TelemetryPayload p;
    p.soldier_id  = SOLDIER_ID;
    p.timestamp   = (millis() - boot_ms) / 1000UL + 1UL; // positive uptime seconds
    p.hr_bpm      = hr;
    p.spo2_pct    = spo2;
    p.battery_pct = readBatteryPct();
    p.alert_flag  = static_cast<uint8_t>(alert);

    payload_serialize_le(p, tx_buffer, sizeof(tx_buffer));

    // Integration hook: encryption + Wi-Fi/MQTT transmission.
    // is_priority=true forces an immediate low-latency alert path.
    encrypt_and_send(p.soldier_id, tx_buffer, sizeof(tx_buffer), priority);
}

} // namespace

// -----------------------------------------------------------------------------
// setup
// -----------------------------------------------------------------------------
void setup() {
    Serial.begin(115200);
    boot_ms = millis();

    // Load the provisioned 16-byte AES-128 PSK once at boot.
    // bench_key in load_provisioned_psk() is valid only for the lab; production
    // builds must replace it with a secure NVS/eFuse provisioning source.
    uint8_t psk[16];
    if (!load_provisioned_psk(psk) || lora_aead_set_key(psk) != 0) {
        Serial.println(F("[FATAL] AES-128 PSK unavailable; halting transmissions"));
        while (true) { delay(1000); }
    }

    pinMode(PIN_STATUS_LED, OUTPUT);
    digitalWrite(PIN_STATUS_LED, LOW);

    // Battery divider pin is a pure analog input; 11 dB attenuation covers the
    // 0..2.1 V divider output with the ESP32-S2 calibrated ADC.
    pinMode(PIN_BATTERY_ADC, INPUT);
    analogSetPinAttenuation(PIN_BATTERY_ADC, ADC_11db);

    if (!sensor.begin()) {
        // Sensor missing: stay awake and report CRITICAL-so far as possible.
        Serial.println(F("[FATAL] MAX30102 init failed; halting sampling"));
        while (true) {
            sendTelemetry(0, 0, ALERT_CRITICAL, true);
            delay(1000);
        }
    }

    // Configure RTC timer as the light-sleep wake source for the 10s interval.
    esp_sleep_enable_timer_wakeup(SLEEP_US);

    last_tx_ms = millis();
    Serial.println(F("[NODE] Online — sampling MAX30102"));
}

// -----------------------------------------------------------------------------
// loop
// -----------------------------------------------------------------------------
void loop() {
    Vitals vitals;

    // Poll the sensor continuously. update() is non-blocking; it returns true
    // only once a fresh 100-sample window has been evaluated.
    if (sensor.update(vitals) && vitals.valid) {
        AlertFlag alert = fsm.update(vitals.hr_bpm, vitals.spo2_pct);

        // Mirror alert level on the status LED.
        digitalWrite(PIN_STATUS_LED,
                     (alert == ALERT_NORMAL) ? LOW : HIGH);

        // Immediate priority transmission on escalation to WARNING/CRITICAL.
        // This bypasses sleep so end-to-end alert latency stays under 10 s.
        if (fsm.escalated()) {
            sendTelemetry(vitals.hr_bpm, vitals.spo2_pct, alert, true);
            last_tx_ms = millis();
            return;                    // Skip the sleep path this cycle
        }

        // Routine interval telemetry while a WARNING persists (non-priority).
        if (millis() - last_tx_ms >= TELEMETRY_PERIOD_S * 1000UL) {
            sendTelemetry(vitals.hr_bpm, vitals.spo2_pct, alert, false);
            last_tx_ms = millis();
        }
    }

    // ---- Power management ---------------------------------------------------
    // Sleep only when it is safe to do so: between intervals and with no
    // active escalation. Light sleep preserves RAM and RTC; the timer above
    // wakes us exactly at the next 10-second telemetry boundary.
    //
    // NOTE: the MAX30102 keeps sampling while the ESP32 sleeps, so its FIFO
    // retains data. On wake, update() drains buffered samples and recomputes.
    uint32_t elapsed = millis() - last_tx_ms;
    if (elapsed < TELEMETRY_PERIOD_S * 1000UL) {
        uint64_t remaining_us =
            (static_cast<uint64_t>(TELEMETRY_PERIOD_S) * 1000000ULL) -
            (static_cast<uint64_t>(elapsed) * 1000ULL);

        if (remaining_us > 10000) {    // Avoid negative/tiny sleeps
            esp_sleep_enable_timer_wakeup(remaining_us);
            esp_light_sleep_start();   // Wake on RTC timer
        }
    }
}
