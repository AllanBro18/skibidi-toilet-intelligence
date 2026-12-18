# Architecture

## System Overview

```mermaid
flowchart LR
  subgraph Wokwi["Wokwi Web Simulator (ESP32)"]
    HC["HC-SR04 Ultrasonic\n(< 40 cm)"] --> SM["Session State Machine\n(IDLE <-> SEATED)"]
    BTN["Pushbutton (Spacebar)\nINPUT_PULLUP"] --> SM
    PIR["PIR Motion Sensor\n(Room-entry window)"] --> SM
    SM -->|"Completed session + NTP"| RB["RAM Ring Buffer (16)"]
    RB -->|"ArduinoMqttClient QoS 1"| MQTT
  end

  MQTT["Public Broker\nbroker.hivemq.com:1883\ntoilet/<prefix>/<device>/session|status"]

  subgraph Local["Local Python Environment"]
    LOG["scripts/mqtt_logger.py\n(QoS 1 subscriber)"] -->|"wokwi_sessions.csv"| DATA["/data/*.csv"]
    GEN["analytics/synthetic/generate.py\n(source=synthetic)"] --> DATA
    DATA -->|"source-isolated"| BASE["analytics/baseline.py\n(14-day rolling)"]
    BASE --> ANOM["analytics/anomaly.py\n(z-score + pattern rules)"]
    ANOM --> OUT["/analytics/out/*"]
    OUT --> EVAL["analytics/evaluate.py"]
  end

  MQTT -->|"Outbound subscribe"| LOG
```

## Edge Session Detection (`firmware/session_detector.h`)

- **Dual-sensor agreement + PIR room-entry gate:** Seat is occupied when the median-of-5 HC-SR04 distance is `< 40.0 cm` **and** the pushbutton (`INPUT_PULLUP`) is held. Entering `SEATED` from `IDLE` also checks for recent PIR motion (`REQUIRE_PIR_ON_ENTRY`, latched for `30 s` in `DEMO_MODE` / `120 s` in production) so sitting still does not break a session once started.
- **Echo timeout handling:** Invalid/timed-out echoes are ignored transiently; `>= 5` consecutive timeouts reset ultrasonic occupancy to `false`.
- **Non-blocking debouncing:** Uses `millis()` without long `delay()` calls.
  - `DEMO_MODE`: 1 s debounce in, 1 s debounce out, 3 s minimum session.
  - Production defaults: 3 s debounce in, 5 s debounce out, 20 s minimum session, 60 min maximum (`truncated = true`, transitions through `WAIT_CLEAR` until unoccupied).
- **Resilience:** Completed sessions are pushed to a 16-slot RAM ring buffer and held until WiFi, NTP (`configTime`), and MQTT are all ready.

## MQTT Contract

- **Topics:** `toilet/<random-prefix>/<device_id>/session` and `toilet/<random-prefix>/<device_id>/status`
- **QoS:** `1` for both session events and LWT/online status messages.
- **Session Payload:**
  ```json
  {
    "device": "toilet-01",
    "start": "2026-11-27T07:12:03+07:00",
    "duration_s": 412,
    "confidence": 0.95,
    "truncated": false,
    "source": "wokwi",
    "fw": "0.1.0"
  }
  ```

## Privacy & Data Retention Policy

- **Edge summarization:** In a real deployment, all raw ultrasonic and pressure readings stay on the microcontroller; only completed session summaries are transmitted.
- **No PII or cameras:** Payloads contain only pseudonymous device IDs, timestamps, and durations.
- **Public broker scope:** `broker.hivemq.com` is used **strictly for simulated data** because Wokwi cannot reach a local broker without a paid Private Gateway.
- **Retention:** Suggested default retention for raw session events is **90 days**, after which only aggregated daily counts/medians are retained.
