#pragma once
// -----------------------------------------------------------------------------
// vitals_state_machine.h — Lightweight HR/SpO2 fatigue & distress classifier
// -----------------------------------------------------------------------------
// States:
//   0 NORMAL   : vitals within baseline
//   1 WARNING  : sustained elevated HR over a rolling window, OR SpO2 in
//                92..94%
//   2 CRITICAL : HR < 45 or > 160 bpm, OR SpO2 < 92%
//
// The state machine also exposes transition edges so the main loop can send a
// priority (low-latency) transmission on any NORMAL->WARNING/CRITICAL change.
// -----------------------------------------------------------------------------

#include <stdint.h>
#include "payload.h"

class VitalsStateMachine {
public:
    // Feed one filtered vitals sample. Returns the current alert level.
    AlertFlag update(uint8_t hr_bpm, uint8_t spo2_pct);

    AlertFlag current() const { return state_; }

    // True only on the cycle where the level increased in severity.
    bool escalated() const { return escalated_; }

private:
    AlertFlag state_{ALERT_NORMAL};
    bool      escalated_{false};

    // Rolling counter: number of consecutive valid cycles with elevated HR.
    uint8_t   elevated_cycles_{0};
};
