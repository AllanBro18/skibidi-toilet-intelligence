---
name: toilet-iot-monitor
description: Build and maintain an IoT system that logs toilet-seating sessions (frequency and duration), developed entirely in the Wokwi ESP32 simulator (no physical hardware). Covers ESP32 firmware in Wokwi, MQTT over a public broker, a lightweight Python MQTT-to-CSV logger, a synthetic data generator, anomaly detection on session data, and accuracy evaluation. Use this skill whenever the task touches Wokwi, diagram.json, ESP32 firmware, MQTT topics or payloads, mqtt_logger, session-detection logic, synthetic data, anomaly detection, or evaluation in this repo, even if the user does not mention the project name.
---

# Toilet IoT Monitor: Agent Skills

## 1. Project context

University IoT project, theme: **quality of life**. The system logs how often and how long a person sits on the toilet, as a proxy for bowel-habit patterns, stores it as time-series, and flags deviations from a personal baseline.

- **No physical hardware exists.** All device work happens in the **Wokwi simulator**. Never assume real sensors, wiring, or a local device network.
- This is a **pattern monitor, not a diagnostic tool**. Never claim to diagnose constipation, diarrhea, or any disease. Use wording like "pattern deviates from baseline".
- Target scenario: **one user per toilet**.
- Reply to the user in **the language they write in** (currently English; they may switch to Indonesian). Code, comments, identifiers, and commit messages in **English**.

## 2. Architecture

```
[Wokwi: ESP32 + HC-SR04 + button + PIR]
        |  WiFi "Wokwi-GUEST"
        v
 public MQTT broker (broker.hivemq.com:1883)
        ^  (outbound subscribe)
        |
[Python mqtt_logger.py] ---> [CSV files in /data] <--- [Python analytics]
                                    ^
                                    |  (synthetic generator writes the same schema)
```

| Layer | Choice | Notes |
|---|---|---|
| MCU | ESP32 DevKit (Wokwi) | Arduino framework |
| Primary sensor | HC-SR04 ultrasonic | Distance slider in Wokwi: below threshold = seated. A VL53L0X may exist in Wokwi's parts list; verify before using |
| Secondary sensor | Pushbutton as "pressure plate" | Held = seat occupied; state machine requires agreement |
| Room-entry sensor | PIR motion (`wokwi-pir-motion-sensor`) | Confirms room entry within a configurable window before `IDLE -> SEATED` (does not require continuous motion while seated) |
| Time | NTP via `configTime` | No RTC; the simulated device has internet access |
| Transport | MQTT over public broker, QoS 1 | The local Mosquitto cannot be reached from Wokwi without the paid Private Gateway |
| Storage | Local CSV files (`/data`) | No Docker/database required for demo |
| Visualisation | HiveMQ WebSocket client + Python outputs | Optional; live MQTT inspection in browser |
| Analytics | Python (pandas, scikit-learn) | |
| Deployment | Wokwi Web + local Python (`uv` / `pip`) | Runs directly on laptop |

If the user later wants a full time-series database + dashboard, a Docker Telegraf/InfluxDB/Grafana stack can be added. Do not build it now.

## 3. Repository layout

```
/firmware        Wokwi project: sketch.ino, diagram.json, wokwi.toml, libraries.txt
/scripts         init_env.py, mqtt_logger.py, .env.example
/analytics       baseline.py, anomaly.py, evaluate.py, synthetic/generate.py
/docs            architecture, scenarios, test-protocol.md, limitations.md
/data            synthetic and evaluation data (generated, no real personal data)
```

## 4. Skills

### 4.1 Session detection firmware (Wokwi)

State machine on the device; never stream raw readings.

```
IDLE -> SEATED -> IDLE
```

- "Occupied" = HC-SR04 distance below `OCCUPIED_CM` (default 40) AND button held (if the secondary sensor is enabled in `config.h`), gated on entry by recent PIR room motion (`REQUIRE_PIR_ON_ENTRY` in `config.h`, latched for `PIR_ENTRY_WINDOW_MS` so sitting still does not terminate a session).
- Enter SEATED after occupied holds for the debounce time; leave after not-occupied holds for the debounce time.
- Production defaults: debounce in 3 s, out 5 s, minimum session 20 s, maximum 60 min (flag `truncated`).
- **Demo mode** (`#define DEMO_MODE`): debounce 1 s, minimum session 3 s, so the simulation is quick to exercise. Print the active mode at boot.
- All thresholds are `constexpr` values in `config.h`.
- Smooth distance readings (median of 5) before thresholding; ignore invalid echoes (timeout = no object).
- Wokwi specifics: connect with `WiFi.begin("Wokwi-GUEST", "", 6)` (channel 6 speeds up connection); pushbutton on `INPUT_PULLUP`; HC-SR04 on two GPIOs defined in `diagram.json`.
- Non-blocking timing with `millis()`; no long `delay()`.
- Keep unsent events in a small RAM ring buffer and resend after reconnect. Reconnect MQTT with backoff and a random client id.
- Get wall-clock time from NTP before publishing; if time is not yet synced, hold events.
- Keep `diagram.json` and the pin definitions in `config.h` consistent; change both together.

### 4.2 MQTT contract

The broker is public, so anyone can read it.

- Use a long random prefix generated once and stored in `.env` / `config.h`: `toilet/<random-id>/<device_id>/session` and `.../status`.
- One message per completed session, QoS 1. Use an LWT on the status topic.
- Payload (JSON, ISO 8601 timestamps, durations in seconds):

```json
{
  "device": "toilet-01",
  "start": "2026-11-27T07:12:03+07:00",
  "duration_s": 412,
  "confidence": 0.9,
  "truncated": false,
  "source": "wokwi",
  "fw": "0.1.0"
}
```

- `source` is `wokwi` for live simulation and `synthetic` for generated data.
- Never put personal identifiers or real data in payloads or topics.
- Do not change field names without updating firmware, MQTT logger, synthetic generator, analytics, and this file together.

### 4.3 Local MQTT capture & storage

- `scripts/mqtt_logger.py` subscribes outbound to `broker.hivemq.com:1883` (`QoS 1`) on `toilet/<prefix>/+/session` and `toilet/<prefix>/+/status` using the topic prefix from `.env`.
- Writes received sessions to `data/wokwi_sessions.csv` with the exact schema from 4.2 (`device`, `start`, `duration_s`, `confidence`, `truncated`, `source`, `fw`) and prints live online/offline LWT updates.
- Secrets and the topic prefix live in `.env` / `firmware/secrets.h` (git-ignored); provide `.env.example` / `firmware/secrets.example.h`.

### 4.4 Analytics

- Baseline per device: rolling mean and standard deviation over the last 14 days for daily count and for session duration.
- Start simple: z-score and rolling median with a documented threshold. Add Isolation Forest or an LSTM autoencoder only if the simple method is shown to be insufficient on the synthetic data.
- Output wording: "pattern deviates from baseline", never medical conclusions.
- Cold start (fewer than 7 days of data): show data, suppress alerts.
- Reproducible: fixed seeds, parameters logged, results saved to `/analytics/out`.

### 4.5 Synthetic data generator

Wokwi runs in roughly real time, so weeks of data must be generated.

- Location: `/analytics/synthetic/generate.py`. CLI arguments: `--days`, `--seed`, `--anomaly-plan`, `--out csv|mqtt`.
- Normal pattern (all values are **configurable simulation defaults, not clinical values**): 1 to 3 sessions per day with a morning peak, durations drawn from a log-normal distribution around a few minutes, small day-to-day variation.
- Anomaly injection with labels, for example: frequency spike for several days, frequency drop, a run of unusually long sessions, a day with no sessions, a sensor-fault burst (many very short sessions).
- Always write ground-truth labels to a separate CSV (`date`, `anomaly_type`) so detection can be scored.
- Tag every generated point `source=synthetic`. Never mix synthetic and live data in one baseline without filtering by `source`.
- Same schema as 4.2, so analytics and dashboards work on both.

### 4.6 Evaluation

Two separate evaluations; report both and do not blur them.

1. **Session detection (Wokwi):** run scripted scenarios by hand or via documented slider/button steps, record ground truth in a CSV (`start`, `end`), and run `evaluate.py` to match detected sessions to ground truth (tolerance default ±30 s) and report precision, recall, F1, and duration MAE. Scenarios: normal use, short visit, standing near the toilet (distance low, button not held), long session, rapid repeat visits, WiFi dropout.
2. **Anomaly detection (synthetic):** score detected anomaly days against the injected labels (precision, recall, F1, detection delay in days).

## 5. Privacy and safety guardrails

- Data of this kind is sensitive. In the real-world design, process on the edge and send summaries only; document this in the report even though the demo uses a public broker.
- The public broker is for **simulated data only**. Never publish anyone's real data.
- Never commit real personal data. Only synthetic or simulated data in `/data`.
- Document retention (suggested default: raw events 90 days) in `/docs`.
- No cameras or identifying sensors.

## 6. Limitations (must appear in `/docs/limitations.md` and the report)

- Validation is simulation-based: no real sensor noise, mounting variation, or multi-user effects.
- Synthetic data reflects assumed patterns, not clinical ground truth; results show the pipeline works, not that it detects real health conditions.
- The system cannot assess stool consistency or any medical state.
- A public broker is used only because of simulator constraints.

## 7. Working agreements

- Before large changes, state the plan briefly and wait for confirmation.
- Small runnable steps, in this order:
  1. Wokwi project: HC-SR04 + button, state machine, serial output
  2. WiFi + NTP + publish to the public broker (check with an MQTT web client)
  3. Local MQTT-to-CSV logger (`scripts/mqtt_logger.py`) capturing live Wokwi sessions to `data/wokwi_sessions.csv`
  4. Synthetic generator + analytics baseline and anomaly detection
  5. Evaluation scripts and limitations doc
- Prefer simple, well-documented solutions; this is a student project that must be explained in a report and demo.
- Do not invent part names, libraries, or Wokwi features. If unsure, check the Wokwi docs or parts list, or ask the user.
- Unit-test the state-machine rules and analytics in `pytest` (and C++ host tests when a compiler/Docker is available).

## 8. Definition of done

- Wokwi project runs and publishes a session event when the slider/button simulate a visit.
- `scripts/mqtt_logger.py` (or HiveMQ WebSocket client) captures live Wokwi session events into `data/wokwi_sessions.csv`.
- `generate.py --days 60 --seed 1` produces synthetic session CSVs and ground-truth labels in `/data`.
- `baseline.py` and `anomaly.py` detect baseline deviations without medical claims.
- `evaluate.py` prints precision, recall, and F1 for both evaluations.
- README explains how to open the Wokwi project, set the topic prefix, and run each part; `limitations.md` is complete.
