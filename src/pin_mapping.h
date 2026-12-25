#pragma once
// -----------------------------------------------------------------------------
// pin_mapping.h — Board pinout for the wearable node (ESP32-S2-DevKitM-1)
// -----------------------------------------------------------------------------
// Wiring:
//   MAX30102 VIN  -> 3V3 (breakout must use 3.3 V logic)
//   MAX30102 GND  -> GND
//   MAX30102 SDA  -> GPIO8  (Arduino-ESP32 default SDA for ESP32-S2)
//   MAX30102 SCL  -> GPIO9  (Arduino-ESP32 default SCL for ESP32-S2)
//   MAX30102 INT  -> GPIO7  (optional; this build polls the FIFO)
//   Battery divider (100k/100k) -> GPIO1 (ADC1_CH0)
//   Status LED    -> GPIO5  (optional external LED, active high)
//
// Notes:
//   * GPIO1..GPIO10 are ADC1 on the ESP32-S2; GPIO11..GPIO20 are ADC2.
//   * The DevKitM-1 onboard RGB LED is GPIO18 and is addressable (WS2812),
//     so it cannot be driven with a plain digitalWrite(). Use GPIO5 for a
//     simple external status LED, or add an addressable-LED driver.
//   * Avoid GPIO0 (boot), GPIO19/20 (native USB), GPIO45/46 (strapping),
//     and the module's internal flash pins (GPIO26..32) for external wiring.
// -----------------------------------------------------------------------------

#include <stdint.h>

// I2C bus
static constexpr uint8_t PIN_I2C_SDA   = 8;
static constexpr uint8_t PIN_I2C_SCL   = 9;
static constexpr uint32_t I2C_CLK_HZ   = 400000;  // Fast mode

// Sensor interrupt (unused in polling build, kept for pin documentation)
static constexpr uint8_t PIN_MAX30102_INT = 7;

// Battery sense + indicator
static constexpr uint8_t PIN_BATTERY_ADC = 1;
static constexpr uint8_t PIN_STATUS_LED  = 5;

// I2C address of MAX30102 (7-bit). SparkFun library default is 0x57.
static constexpr uint8_t MAX30102_I2C_ADDR = 0x57;
