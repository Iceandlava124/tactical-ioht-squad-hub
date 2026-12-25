#pragma once
// -----------------------------------------------------------------------------
// max30102_sensor.h — MAX30102 acquisition + filtering wrapper
// -----------------------------------------------------------------------------
// Uses the SparkFun MAX3010x driver and Maxim's spo2_algorithm. Provides:
//  - begin()        : I2C setup and device detection
//  - update()       : non-blocking acquisition; returns true when a fresh,
//                     filtered HR/SpO2 pair is available
//  - skin contact   : IR-based worn/not-worn flag (invalid readings discarded)
//  - filtering      : median-of-3 over raw samples + EMA over computed vitals
// -----------------------------------------------------------------------------

#include <stdint.h>
#include "payload.h"

struct Vitals {
    uint8_t hr_bpm{0};     // Filtered heart rate
    uint8_t spo2_pct{0};   // Filtered SpO2
    bool    worn{false};   // IR skin-contact detection
    bool    valid{false};  // Both vitals valid and subject worn
};

class Max30102Sensor {
public:
    bool begin();

    // Call frequently from loop(). Fills the internal 100-sample FIFO window
    // at 100 sps; once a window is complete, runs the Maxim algorithm and
    // returns true with filtered results in `out`.
    bool update(Vitals& out);

private:
    // Raw IR threshold check: sensor covered by skin vs. uncovered.
    bool skinContactDetected(uint32_t ir_value) const;

    // Median-of-3 helper and EMA smoothing helper.
    static uint8_t median3(uint8_t a, uint8_t b, uint8_t c);
    static uint8_t ema(uint8_t prev, uint8_t sample, float alpha);

    // Raw buffers for the Maxim algorithm (uint32_t on ESP32 targets).
    uint32_t ir_buffer_[100]{};
    uint32_t red_buffer_[100]{};
    int      buffer_index_{0};
    bool     window_full_{false};

    // Filter history.
    uint8_t  last_hr_raw_[3]{0, 0, 0};
    uint8_t  hr_median_hist_{0};
    uint8_t  hr_ema_{0};

    uint8_t  last_spo2_raw_[3]{0, 0, 0};
    uint8_t  spo2_median_hist_{0};
    uint8_t  spo2_ema_{0};

    uint8_t  raw_index_{0};
};
