#pragma once

#include <cstddef>
#include <cstdint>

// Comment out DEMO_MODE to use production debounce and minimum session timings.
#define DEMO_MODE

#if __has_include("secrets.h")
#include "secrets.h"
#endif

#ifndef MQTT_TOPIC_PREFIX
#define MQTT_TOPIC_PREFIX "REPLACE_WITH_RANDOM_PREFIX"
#endif

namespace config {

// GPIO pins (must match firmware/diagram.json)
constexpr uint8_t PIN_TRIG = 5;
constexpr uint8_t PIN_ECHO = 18;
constexpr uint8_t PIN_BUTTON = 4;
constexpr uint8_t PIN_PIR = 19;

// Sensor and filtering settings
constexpr bool USE_SECONDARY_SENSOR = true;
constexpr bool USE_PIR_SENSOR = true;
constexpr bool REQUIRE_PIR_ON_ENTRY = true;
constexpr float OCCUPIED_CM = 40.0f;
constexpr size_t MEDIAN_WINDOW = 5;
constexpr size_t MAX_CONSECUTIVE_TIMEOUTS = 5;
constexpr uint32_t SAMPLE_INTERVAL_MS = 200;
constexpr unsigned long PULSE_TIMEOUT_US = 25000UL;

// Session state-machine timings
#ifdef DEMO_MODE
constexpr bool IS_DEMO_MODE = true;
constexpr uint32_t DEBOUNCE_IN_MS = 1000;
constexpr uint32_t DEBOUNCE_OUT_MS = 1000;
constexpr uint32_t MIN_SESSION_MS = 3000;
constexpr uint32_t PIR_ENTRY_WINDOW_MS = 30000;
#else
constexpr bool IS_DEMO_MODE = false;
constexpr uint32_t DEBOUNCE_IN_MS = 3000;
constexpr uint32_t DEBOUNCE_OUT_MS = 5000;
constexpr uint32_t MIN_SESSION_MS = 20000;
constexpr uint32_t PIR_ENTRY_WINDOW_MS = 120000;
#endif
constexpr uint32_t MAX_SESSION_MS = 3600000;  // 60 minutes

// WiFi, NTP, and MQTT settings
constexpr char WIFI_SSID[] = "Wokwi-GUEST";
constexpr char WIFI_PASSWORD[] = "";
constexpr int32_t WIFI_CHANNEL = 6;

constexpr long TZ_OFFSET_SEC = 7 * 3600;  // UTC+07:00 (WIB)
constexpr int DST_OFFSET_SEC = 0;

constexpr char MQTT_BROKER[] = "broker.hivemq.com";
constexpr uint16_t MQTT_PORT = 1883;
constexpr char DEVICE_ID[] = "toilet-01";
constexpr char FW_VERSION[] = "0.1.0";
constexpr char SOURCE_TAG[] = "wokwi";

}  // namespace config
