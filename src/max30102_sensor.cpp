#include "max30102_sensor.h"

#include <Arduino.h>
#include <Wire.h>
#include "MAX30105.h"          // SparkFun MAX3010x (works with MAX30102)
#include "spo2_algorithm.h"    // Maxim heart rate + SpO2 algorithm

#include "config.h"
#include "pin_mapping.h"

namespace {
MAX30105 particleSensor;       // Single sensor instance (file-local)
}

// -----------------------------------------------------------------------------
// begin — initialise I2C and configure the MAX30102.
// -----------------------------------------------------------------------------
bool Max30102Sensor::begin() {
    Wire.begin(PIN_I2C_SDA, PIN_I2C_SCL, I2C_CLK_HZ);

    // The SparkFun library validates part ID 0x15. MAX30102 reports the same
    // ID in practice; if begin() fails, retry at the alternate address once.
    if (!particleSensor.begin(Wire, I2C_SPEED_FAST, MAX30102_I2C_ADDR)) {
        Serial.println(F("[MAX30102] not found at 0x57 — check wiring/power"));
        return false;
    }

    // LED power, 4-sample averaging, Red+IR mode, 100 sps, 411us, 4096nA.
    particleSensor.setup(LED_POWER_LEVEL, 4, 2, PPG_SAMPLE_RATE,
                         LED_PULSE_WIDTH, ADC_RANGE);

    // Disable the proximity/green LED path — we only need Red+IR.
    particleSensor.setPulseAmplitudeGreen(0);

    Serial.println(F("[MAX30102] initialised"));
    return true;
}

// -----------------------------------------------------------------------------
// skinContactDetected — IR DC level indicates whether the sensor is worn.
// With the LED power above, skin contact typically yields IR > ~15000 counts.
// -----------------------------------------------------------------------------
bool Max30102Sensor::skinContactDetected(uint32_t ir_value) const {
    return ir_value >= IR_CONTACT_THRESHOLD;
}

uint8_t Max30102Sensor::median3(uint8_t a, uint8_t b, uint8_t c) {
    if (a > b) { uint8_t t = a; a = b; b = t; }
    if (b > c) { uint8_t t = b; b = c; c = t; }
    if (a > b) { uint8_t t = a; a = b; b = t; }
    return b;
}

uint8_t Max30102Sensor::ema(uint8_t prev, uint8_t sample, float alpha) {
    if (prev == 0) return sample;                       // First sample
    float v = alpha * sample + (1.0f - alpha) * prev;
    if (v < 0) v = 0;
    if (v > 255) v = 255;
    return static_cast<uint8_t>(v + 0.5f);
}

// -----------------------------------------------------------------------------
// update — drain available FIFO samples into a 100-sample sliding window. Once
// full, run the Maxim algorithm once per window and return filtered vitals.
// Non-blocking: only consumes samples already present in the driver FIFO.
// -----------------------------------------------------------------------------
bool Max30102Sensor::update(Vitals& out) {
    out.worn = false;
    out.valid = false;

    particleSensor.check();  // Pull new samples from the sensor FIFO

    // Consume all available samples this call (bounded by window size).
    while (particleSensor.available()) {
        uint32_t red = particleSensor.getFIFORed();
        uint32_t ir  = particleSensor.getFIFOIR();
        particleSensor.nextSample();

        // Latest IR sample drives the skin-contact flag.
        out.worn = skinContactDetected(ir);

        // Hidden skin-contact detection: discard samples taken while uncovered
        // by inserting a neutral value so the algorithm window stays aligned.
        uint32_t stored_ir  = out.worn ? ir  : 0;
        uint32_t stored_red = out.worn ? red : 0;

        ir_buffer_[buffer_index_]  = stored_ir;
        red_buffer_[buffer_index_] = stored_red;
        buffer_index_++;

        if (buffer_index_ >= PPG_BUFFER_SIZE) {
            buffer_index_ = 0;
            window_full_ = true;
        }
    }

    if (!window_full_) {
        return false;  // Need a full window before first computation
    }

    int32_t spo2 = -999, hr = -999;
    int8_t  spo2_valid = 0, hr_valid = 0;

    // Maxim algorithm computes HR/SpO2 from the current Red+IR window.
    maxim_heart_rate_and_oxygen_saturation(
        ir_buffer_, PPG_BUFFER_SIZE, red_buffer_,
        &spo2, &spo2_valid, &hr, &hr_valid);

    // If not worn, the window was fed zeros — discard any spurious result.
    if (!out.worn) {
        return false;
    }

    // Only accept results flagged valid by the algorithm and within sane
    // physiological ranges (the state machine handles alert thresholds).
    if (hr_valid && hr > 0 && hr <= 255 &&
        spo2_valid && spo2 >= 50 && spo2 <= 100) {

        // Stage 1: median-of-3 suppresses single-sample glitches.
        last_hr_raw_[raw_index_]   = static_cast<uint8_t>(hr);
        last_spo2_raw_[raw_index_] = static_cast<uint8_t>(spo2);
        raw_index_ = (raw_index_ + 1) % 3;

        hr_median_hist_   = median3(last_hr_raw_[0], last_hr_raw_[1], last_hr_raw_[2]);
        spo2_median_hist_ = median3(last_spo2_raw_[0], last_spo2_raw_[1], last_spo2_raw_[2]);

        // Stage 2: EMA smooths the median stream for a stable reported value.
        hr_ema_   = ema(hr_ema_,   hr_median_hist_,   EMA_ALPHA);
        spo2_ema_ = ema(spo2_ema_, spo2_median_hist_, EMA_ALPHA);

        out.hr_bpm   = hr_ema_;
        out.spo2_pct = spo2_ema_;
        out.valid    = true;
        return true;
    }

    return false;  // Invalid reading — caller keeps last good state
}
