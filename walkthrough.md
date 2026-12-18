# Toilet IoT Monitor — Walkthrough

## Changes Made

1. **Specification Updated ([skills.md](file:///c:/Users/allan/Documents/Coding/iot/skills.md))**
   - Removed the Docker/Telegraf/InfluxDB/Grafana requirement in favor of a lightweight Python MQTT-to-CSV logger (`scripts/mqtt_logger.py`) and local CSV storage in `/data`.

2. **Environment & Live MQTT Capture ([scripts/](file:///c:/Users/allan/Documents/Coding/iot/scripts/init_env.py))**
   - [init_env.py](file:///c:/Users/allan/Documents/Coding/iot/scripts/init_env.py): Generates a shared random `MQTT_TOPIC_PREFIX` (`e755fd81c60384f4`) into git-ignored `.env` and `firmware/secrets.h`.
   - [mqtt_logger.py](file:///c:/Users/allan/Documents/Coding/iot/scripts/mqtt_logger.py): Subscribes outbound to `broker.hivemq.com:1883` (`QoS 1`) and appends live Wokwi `.../session` JSON messages to `data/wokwi_sessions.csv` while logging `.../status` LWT events.

3. **Wokwi ESP32 Firmware ([firmware/](file:///c:/Users/allan/Documents/Coding/iot/firmware/sketch.ino))**
   - [diagram.json](file:///c:/Users/allan/Documents/Coding/iot/firmware/diagram.json): `board-esp32-devkit-c-v4` + `wokwi-hc-sr04` + `wokwi-pushbutton` (bound to `Spacebar`).
   - [config.h](file:///c:/Users/allan/Documents/Coding/iot/firmware/config.h): `DEMO_MODE` enabled by default (`1 s` debounce in/out, `3 s` min session), `constexpr` thresholds, `+07:00` NTP offset.
   - [session_detector.h](file:///c:/Users/allan/Documents/Coding/iot/firmware/session_detector.h): Pure C++17 median-of-5 filter, dual-sensor state machine (`IDLE -> SEATED -> IDLE` + `WAIT_CLEAR` on 60 min truncation), and 16-slot RAM ring buffer.
   - [sketch.ino](file:///c:/Users/allan/Documents/Coding/iot/firmware/sketch.ino): Non-blocking `millis()` sampling, `Wokwi-GUEST` WiFi (channel 6, 20 s retry), NTP sync, `ArduinoMqttClient` QoS 1 publishing, and retained LWT.

4. **Synthetic Data, Analytics & Evaluation ([analytics/](file:///c:/Users/allan/Documents/Coding/iot/analytics/evaluate.py))**
   - [generate.py](file:///c:/Users/allan/Documents/Coding/iot/analytics/synthetic/generate.py): Reproducible seeded generator (`--out csv|mqtt|both`) producing `data/synthetic_sessions.csv` (`source=synthetic`) and `data/synthetic_labels.csv`.
   - [baseline.py](file:///c:/Users/allan/Documents/Coding/iot/analytics/baseline.py) & [anomaly.py](file:///c:/Users/allan/Documents/Coding/iot/analytics/anomaly.py): Source-isolated 14-day shifted rolling baselines, 7-day cold-start suppression, z-score + pattern deviation rules using `"pattern deviates from baseline"` wording.
   - [evaluate.py](file:///c:/Users/allan/Documents/Coding/iot/analytics/evaluate.py): Separate Wokwi session matching (`±30 s`, Duration MAE) and synthetic anomaly day/episode delay evaluation.

5. **Documentation**
   - [README.md](file:///c:/Users/allan/Documents/Coding/iot/README.md), [architecture.md](file:///c:/Users/allan/Documents/Coding/iot/docs/architecture.md), [scenarios.md](file:///c:/Users/allan/Documents/Coding/iot/docs/scenarios.md), [test-protocol.md](file:///c:/Users/allan/Documents/Coding/iot/docs/test-protocol.md), [limitations.md](file:///c:/Users/allan/Documents/Coding/iot/docs/limitations.md), and [wokwi_ground_truth_template.csv](file:///c:/Users/allan/Documents/Coding/iot/data/wokwi_ground_truth_template.csv).

## Validation Results

- **Python Unit Tests (`pytest tests/ -v`):** **6 passed** in `16.96s` ([test_analytics.py](file:///c:/Users/allan/Documents/Coding/iot/tests/test_analytics.py), [test_evaluate.py](file:///c:/Users/allan/Documents/Coding/iot/tests/test_evaluate.py)).
- **60-Day Synthetic Pipeline (`--days 60 --seed 1`):**
  - Generated **138** synthetic sessions and **60** daily labels.
  - Anomaly detection flagged **12** days across all 5 injected anomaly episodes (`frequency_spike`, `zero_sessions_day`, `long_sessions`, `sensor_fault_burst`, `frequency_drop`).
  - Synthetic evaluation: **Precision = 0.917**, **Recall = 0.917**, **F1 = 0.917**, **Mean Detection Delay = 0.0 days** (`TP=11, FP=1, FN=1`).
- **C++ Host Tests ([test_session_detector.cpp](file:///c:/Users/allan/Documents/Coding/iot/tests/test_session_detector.cpp)):** Not run locally because Docker Desktop and a native `g++` compiler are not running/installed on this machine.
