#include "vitals_state_machine.h"
#include "config.h"

// -----------------------------------------------------------------------------
// update — classify vitals into NORMAL / WARNING / CRITICAL.
//
// Precedence: CRITICAL rules are checked first, then WARNING, else NORMAL.
// "Sustained elevated HR" means HR > HR_ELEVATED_LIMIT for HR_SUSTAINED_CYCLES
// consecutive valid evaluation cycles (a rolling window in the time domain).
// -----------------------------------------------------------------------------
AlertFlag VitalsStateMachine::update(uint8_t hr_bpm, uint8_t spo2_pct) {
    escalated_ = false;

    AlertFlag next = ALERT_NORMAL;

    // ---- CRITICAL conditions (hard physiological limits) -------------------
    if (hr_bpm < HR_CRITICAL_LOW || hr_bpm > HR_CRITICAL_HIGH ||
        spo2_pct < SPO2_CRITICAL_LOW) {
        next = ALERT_CRITICAL;
        elevated_cycles_ = 0;  // Reset rolling window on hard event
    }
    // ---- WARNING conditions -------------------------------------------------
    else {
        // Rolling window: accumulate consecutive elevated-HR cycles.
        if (hr_bpm > HR_ELEVATED_LIMIT) {
            if (elevated_cycles_ < 255) elevated_cycles_++;
        } else {
            elevated_cycles_ = 0;  // Window resets when HR drops
        }

        bool hr_sustained = (elevated_cycles_ >= HR_SUSTAINED_CYCLES);
        bool spo2_warning = (spo2_pct >= SPO2_WARN_LOW &&
                             spo2_pct <= SPO2_WARN_HIGH);

        if (hr_sustained || spo2_warning) {
            next = ALERT_WARNING;
        }
    }

    // Detect escalation (NORMAL/WARNING -> higher severity).
    if (static_cast<uint8_t>(next) > static_cast<uint8_t>(state_)) {
        escalated_ = true;
    }

    state_ = next;
    return state_;
}
