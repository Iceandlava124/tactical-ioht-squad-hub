#pragma once
// -----------------------------------------------------------------------------
// config.h — Compile-time configuration for the soldier health-monitoring node
// -----------------------------------------------------------------------------
// All tunable constants live here so firmware behaviour can be changed without
// touching algorithm or driver code. Target framework: Arduino-ESP32 (ESP-IDF
// under the hood). I2C + light sleep APIs are Arduino-ESP32 core APIs.
// -----------------------------------------------------------------------------

#include <stdint.h>

// ---- Identity / timing ------------------------------------------------------
static constexpr uint16_t SOLDIER_ID        = 0x0137;  // Unique node ID
static constexpr uint32_t TELEMETRY_PERIOD_S = 10;      // Normal interval (s)

// ---- MAX30102 acquisition ---------------------------------------------------
// The Maxim algorithm needs 100 samples at 25 sps (~4 s of data). We sample at
// 100 sps and keep a sliding 100-sample window (see PPG_WINDOW_SIZE below).
static constexpr int      PPG_BUFFER_SIZE   = 100;      // Samples fed to algo
static constexpr int      PPG_SAMPLE_RATE   = 100;      // Hz (sps)
static constexpr uint8_t  LED_POWER_LEVEL   = 0x24;     // ~7.2 mA per LED
static constexpr int      LED_PULSE_WIDTH   = 411;      // us (long range)
static constexpr int      ADC_RANGE         = 4096;     // nA full scale

// IR "skin contact" threshold. Raw IR counts when the sensor is covered by a
// finger/wrist are typically > 20000 with the above LED power; < ~5000 means
// the sensor is uncovered or badly positioned. Tune per mechanical design.
static constexpr uint32_t IR_CONTACT_THRESHOLD = 15000;

// ---- Fatigue / distress thresholds -----------------------------------------
static constexpr uint8_t HR_BASELINE_MIN   = 55;   // bpm, below => low (rest)
static constexpr uint8_t HR_BASELINE_MAX   = 100;  // bpm, above => elevated
static constexpr uint8_t HR_ELEVATED_LIMIT  = 110;  // bpm, "sustained high"
static constexpr uint8_t HR_CRITICAL_LOW    = 45;   // bpm
static constexpr uint8_t HR_CRITICAL_HIGH   = 160;  // bpm
static constexpr uint8_t SPO2_WARN_LOW      = 92;   // %
static constexpr uint8_t SPO2_WARN_HIGH     = 94;   // % (92..94 => WARNING)
static constexpr uint8_t SPO2_CRITICAL_LOW  = 92;   // % (< this => CRITICAL)

// Sustained-elevation rule: HR must exceed HR_ELEVATED_LIMIT for this many
// consecutive, valid 4-second PPG evaluation cycles before raising WARNING.
static constexpr uint8_t HR_SUSTAINED_CYCLES = 3;    // ~12 s

// Filtering: simple median-of-3 on each computed vitals value + EMA smoothing.
static constexpr float   EMA_ALPHA          = 0.35f; // 0..1, higher = faster

// ---- Sleep / power ----------------------------------------------------------
// Light sleep dwell is TELEMETRY_PERIOD_S; the RTC timer wakes us in time.
// Warning/critical transitions bypass sleep and transmit immediately.
static constexpr uint64_t SLEEP_US = TELEMETRY_PERIOD_S * 1000000ULL;

// ---- Battery model ----------------------------------------------------------
// Estimation only (no fuel-gauge IC in the BOM). A real design would replace
// this with ADC + calibration curve from battery_voltage_mV().
static constexpr uint16_t BATTERY_FULL_MV  = 4200;
static constexpr uint16_t BATTERY_EMPTY_MV = 3300;
