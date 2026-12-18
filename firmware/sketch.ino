#include <Arduino.h>
#include <ArduinoMqttClient.h>
#include <WiFi.h>
#include <cstring>
#include <ctime>

#include "config.h"
#include "session_detector.h"

namespace {

constexpr time_t MIN_VALID_EPOCH = 1700000000L;  // 2023-11-14 UTC

WiFiClient g_wifi_client;
MqttClient g_mqtt_client(g_wifi_client);

toilet_iot::SessionDetector g_detector([]() {
  toilet_iot::DetectorConfig cfg;
  cfg.occupied_cm = config::OCCUPIED_CM;
  cfg.use_secondary_sensor = config::USE_SECONDARY_SENSOR;
  cfg.use_pir_sensor = config::USE_PIR_SENSOR;
  cfg.require_pir_on_entry = config::REQUIRE_PIR_ON_ENTRY;
  cfg.pir_entry_window_ms = config::PIR_ENTRY_WINDOW_MS;
  cfg.debounce_in_ms = config::DEBOUNCE_IN_MS;
  cfg.debounce_out_ms = config::DEBOUNCE_OUT_MS;
  cfg.min_session_ms = config::MIN_SESSION_MS;
  cfg.max_session_ms = config::MAX_SESSION_MS;
  cfg.max_consecutive_timeouts = config::MAX_CONSECUTIVE_TIMEOUTS;
  return cfg;
}());

toilet_iot::SessionRingBuffer<16> g_pending_sessions;

char g_session_topic[96];
char g_status_topic[96];
char g_client_id[32];

uint32_t g_last_sample_ms = 0;
uint32_t g_last_wifi_attempt_ms = 0;
uint32_t g_last_mqtt_attempt_ms = 0;
uint32_t g_mqtt_backoff_ms = 2000;
bool g_ntp_configured = false;
bool g_ntp_logged = false;
bool g_prev_pir_high = false;

float read_ultrasonic_cm(bool& valid) {
  digitalWrite(config::PIN_TRIG, LOW);
  delayMicroseconds(2);
  digitalWrite(config::PIN_TRIG, HIGH);
  delayMicroseconds(10);
  digitalWrite(config::PIN_TRIG, LOW);

  const unsigned long duration_us =
      pulseIn(config::PIN_ECHO, HIGH, config::PULSE_TIMEOUT_US);
  if (duration_us == 0) {
    valid = false;
    return -1.0f;
  }
  valid = true;
  return (static_cast<float>(duration_us) * 0.0343f) * 0.5f;
}

bool is_time_synced() {
  return time(nullptr) > MIN_VALID_EPOCH;
}

void format_iso8601_from_start_ms(uint32_t start_ms, char* out, size_t out_len) {
  const time_t now_epoch = time(nullptr);
  const uint32_t age_s = (millis() - start_ms) / 1000UL;
  const time_t start_epoch = now_epoch - static_cast<time_t>(age_s);

  struct tm tm_info {};
  localtime_r(&start_epoch, &tm_info);

  const long tz_abs = (config::TZ_OFFSET_SEC >= 0) ? config::TZ_OFFSET_SEC : -config::TZ_OFFSET_SEC;
  const char tz_sign = (config::TZ_OFFSET_SEC >= 0) ? '+' : '-';
  const int tz_hours = static_cast<int>(tz_abs / 3600);
  const int tz_mins = static_cast<int>((tz_abs % 3600) / 60);

  snprintf(out, out_len, "%04d-%02d-%02dT%02d:%02d:%02d%c%02d:%02d",
           tm_info.tm_year + 1900, tm_info.tm_mon + 1, tm_info.tm_mday,
           tm_info.tm_hour, tm_info.tm_min, tm_info.tm_sec,
           tz_sign, tz_hours, tz_mins);
}

void build_topics_and_id() {
  snprintf(g_session_topic, sizeof(g_session_topic), "toilet/%s/%s/session",
           MQTT_TOPIC_PREFIX, config::DEVICE_ID);
  snprintf(g_status_topic, sizeof(g_status_topic), "toilet/%s/%s/status",
           MQTT_TOPIC_PREFIX, config::DEVICE_ID);
  const uint32_t rand_id = esp_random();
  snprintf(g_client_id, sizeof(g_client_id), "%s-%08lx",
           config::DEVICE_ID, static_cast<unsigned long>(rand_id));
}

void maintain_wifi(uint32_t now_ms) {
  const wl_status_t status = WiFi.status();
  if (status == WL_CONNECTED) {
    if (!g_ntp_configured) {
      configTime(config::TZ_OFFSET_SEC, config::DST_OFFSET_SEC,
                 "pool.ntp.org", "time.nist.gov");
      g_ntp_configured = true;
      Serial.print("[WiFi] Connected, IP=");
      Serial.println(WiFi.localIP());
      Serial.println("[NTP] Sync requested...");
    }
    if (!g_ntp_logged && is_time_synced()) {
      g_ntp_logged = true;
      char buf[32];
      format_iso8601_from_start_ms(now_ms, buf, sizeof(buf));
      Serial.print("[NTP] Time synced: ");
      Serial.println(buf);
    }
    return;
  }

  // Avoid interrupting an in-progress DHCP/association handshake; only re-call WiFi.begin() every 20s.
  if (now_ms - g_last_wifi_attempt_ms >= 20000UL) {
    g_last_wifi_attempt_ms = now_ms;
    Serial.print("[WiFi] Still waiting (status=");
    Serial.print(static_cast<int>(status));
    Serial.println("), retrying Wokwi-GUEST...");
    WiFi.disconnect(false);
    WiFi.begin(config::WIFI_SSID, config::WIFI_PASSWORD, config::WIFI_CHANNEL);
  }
}

void maintain_mqtt(uint32_t now_ms) {
  if (WiFi.status() != WL_CONNECTED) {
    return;
  }

  g_mqtt_client.poll();
  if (g_mqtt_client.connected()) {
    return;
  }

  if (now_ms - g_last_mqtt_attempt_ms < g_mqtt_backoff_ms) {
    return;
  }
  g_last_mqtt_attempt_ms = now_ms;

  char lwt_payload[160];
  snprintf(lwt_payload, sizeof(lwt_payload),
           "{\"device\":\"%s\",\"status\":\"offline\",\"online\":false,\"fw\":\"%s\"}",
           config::DEVICE_ID, config::FW_VERSION);

  g_mqtt_client.setId(g_client_id);
  g_mqtt_client.beginWill(g_status_topic, strlen(lwt_payload), true, 1);
  g_mqtt_client.print(lwt_payload);
  g_mqtt_client.endWill();

  Serial.print("[MQTT] Connecting to ");
  Serial.print(config::MQTT_BROKER);
  Serial.print(":");
  Serial.println(config::MQTT_PORT);

  if (!g_mqtt_client.connect(config::MQTT_BROKER, config::MQTT_PORT)) {
    Serial.print("[MQTT] Connect failed, err=");
    Serial.print(g_mqtt_client.connectError());
    Serial.print(" (retry in ");
    Serial.print(g_mqtt_backoff_ms / 1000UL);
    Serial.println("s)");
    g_mqtt_backoff_ms = (g_mqtt_backoff_ms < 30000UL) ? (g_mqtt_backoff_ms * 2UL) : 30000UL;
    return;
  }

  g_mqtt_backoff_ms = 2000UL;
  Serial.println("[MQTT] Connected.");

  char online_payload[192];
  snprintf(online_payload, sizeof(online_payload),
           "{\"device\":\"%s\",\"status\":\"online\",\"online\":true,\"fw\":\"%s\",\"mode\":\"%s\"}",
           config::DEVICE_ID, config::FW_VERSION,
           config::IS_DEMO_MODE ? "demo" : "production");

  g_mqtt_client.beginMessage(g_status_topic, true, 1);
  g_mqtt_client.print(online_payload);
  g_mqtt_client.endMessage();
}

void flush_pending_sessions() {
  if (g_pending_sessions.empty() || !g_mqtt_client.connected() || !is_time_synced()) {
    return;
  }

  const toilet_iot::CompletedSession& session = g_pending_sessions.peek();
  char start_iso[32];
  format_iso8601_from_start_ms(session.start_ms, start_iso, sizeof(start_iso));

  char payload[256];
  snprintf(payload, sizeof(payload),
           "{\"device\":\"%s\",\"start\":\"%s\",\"duration_s\":%lu,"
           "\"confidence\":%.2f,\"truncated\":%s,\"source\":\"%s\",\"fw\":\"%s\"}",
           config::DEVICE_ID,
           start_iso,
           static_cast<unsigned long>(session.duration_s),
           session.confidence,
           session.truncated ? "true" : "false",
           config::SOURCE_TAG,
           config::FW_VERSION);

  g_mqtt_client.beginMessage(g_session_topic, false, 1);
  g_mqtt_client.print(payload);
  const int ack = g_mqtt_client.endMessage();

  if (ack == 1) {
    Serial.print("[MQTT] Published QoS 1 session: ");
    Serial.println(payload);
    g_pending_sessions.pop();
  } else {
    Serial.println("[MQTT] Publish failed; keeping session in ring buffer.");
  }
}

void sample_sensors(uint32_t now_ms) {
  if (now_ms - g_last_sample_ms < config::SAMPLE_INTERVAL_MS) {
    return;
  }
  g_last_sample_ms = now_ms;

  bool dist_valid = false;
  const float dist_cm = read_ultrasonic_cm(dist_valid);
  const bool button_pressed = (digitalRead(config::PIN_BUTTON) == LOW);
  const bool pir_motion = config::USE_PIR_SENSOR && (digitalRead(config::PIN_PIR) == HIGH);

  if (pir_motion && !g_prev_pir_high) {
    Serial.print("[PIR] Motion detected (room-entry window ");
    Serial.print(config::PIR_ENTRY_WINDOW_MS / 1000UL);
    Serial.println("s)");
  }
  g_prev_pir_high = pir_motion;

  const auto res = g_detector.update(now_ms, dist_cm, dist_valid, button_pressed, pir_motion);

  if (res.state_changed) {
    const char* state_name =
        (res.new_state == toilet_iot::State::IDLE)
            ? "IDLE"
            : (res.new_state == toilet_iot::State::SEATED ? "SEATED" : "WAIT_CLEAR");
    Serial.print("[FSM] -> ");
    Serial.print(state_name);
    Serial.print(" (dist=");
    Serial.print(dist_valid ? dist_cm : -1.0f, 1);
    Serial.print("cm, btn=");
    Serial.print(button_pressed ? "PRESSED" : "RELEASED");
    Serial.print(", pir=");
    Serial.print(g_detector.pir_entry_active(now_ms) ? "ACTIVE" : "IDLE");
    Serial.println(")");
  }

  if (res.session_completed) {
    Serial.print("[FSM] Session completed: duration_s=");
    Serial.print(res.session.duration_s);
    Serial.print(", confidence=");
    Serial.print(res.session.confidence, 2);
    Serial.print(", truncated=");
    Serial.println(res.session.truncated ? "true" : "false");
    g_pending_sessions.push(res.session);
  }
}

}  // namespace

void setup() {
  Serial.begin(115200);
  delay(200);

  pinMode(config::PIN_TRIG, OUTPUT);
  pinMode(config::PIN_ECHO, INPUT);
  pinMode(config::PIN_BUTTON, INPUT_PULLUP);
  pinMode(config::PIN_PIR, INPUT);
  digitalWrite(config::PIN_TRIG, LOW);

  build_topics_and_id();

  Serial.println("=========================================");
  Serial.println("Toilet IoT Monitor - ESP32 Wokwi Firmware");
  Serial.print("Mode: ");
  Serial.println(config::IS_DEMO_MODE ? "DEMO_MODE (1s/1s/3s)" : "PRODUCTION (3s/5s/20s)");
  Serial.print("Firmware: ");
  Serial.println(config::FW_VERSION);
  Serial.print("Session topic: ");
  Serial.println(g_session_topic);
  Serial.print("Status topic:  ");
  Serial.println(g_status_topic);
  if (strcmp(MQTT_TOPIC_PREFIX, "REPLACE_WITH_RANDOM_PREFIX") == 0) {
    Serial.println("[WARN] MQTT_TOPIC_PREFIX is still placeholder! Run scripts/init_env.py.");
  }
  Serial.println("=========================================");

  WiFi.mode(WIFI_STA);
  WiFi.begin(config::WIFI_SSID, config::WIFI_PASSWORD, config::WIFI_CHANNEL);
  g_last_wifi_attempt_ms = millis();
}

void loop() {
  const uint32_t now_ms = millis();
  sample_sensors(now_ms);
  maintain_wifi(now_ms);
  maintain_mqtt(now_ms);
  flush_pending_sessions();
}
