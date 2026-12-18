# Toilet IoT Monitor

A simulation-only university IoT project (**quality of life**) that detects toilet-seating sessions in the **Wokwi ESP32 simulator**, publishes session summaries over **MQTT (QoS 1)**, captures them locally to CSV, and flags deviations from a 14-day rolling personal baseline in Python.

> **Disclaimer:** This is a **pattern monitor, not a diagnostic tool**. It never makes medical conclusions and only uses simulated/synthetic data.

## Quickstart

### 1. Initialize Topic Prefix & Python Environment
```powershell
python scripts/init_env.py
uv sync
```
This generates a shared random `MQTT_TOPIC_PREFIX` in `.env` and `firmware/secrets.h` (both git-ignored).

### 2. Run the Wokwi ESP32 Simulation
1. Start **either** the Python MQTT logger **or** Node-RED (optional, both save live Wokwi sessions to `data/wokwi_sessions.csv`):
   - **Option A — Python logger:**
     ```powershell
     .venv\Scripts\python.exe scripts/mqtt_logger.py
     ```
   - **Option B — Node-RED flow + live web view:**
     ```powershell
     npx node-red -u nodered
     ```
     Then open Node-RED editor at `http://localhost:1880` and the live status page at `http://localhost:1880/toilet-monitor`.
2. Open [Wokwi](https://wokwi.com/) → **New Project** → **ESP32** and upload all files from `firmware/`:
   - `sketch.ino`, `config.h`, `session_detector.h`, `secrets.h`, `diagram.json`, `libraries.txt`
3. Start the simulation. In `DEMO_MODE` (enabled by default in `firmware/config.h`):
   - Click `pir1` → **Simulate Motion** (opens a 30 s room-entry window).
   - Set `ultrasonic1` **< 40 cm** and hold **Spacebar** (`btn1`) for **≥ 3 s**, then release for **≥ 1 s**.
   - Watch the QoS 1 JSON session appear in `scripts/mqtt_logger.py` (or the [HiveMQ WebSocket Client](https://www.hivemq.com/demos/websocket-client/) subscribed to `toilet/<prefix>/toilet-01/#`).

### 3. Generate Synthetic Data, Detect Anomalies & Evaluate
```powershell
.venv\Scripts\python.exe analytics/synthetic/generate.py --days 60 --seed 1 --out csv
.venv\Scripts\python.exe analytics/baseline.py --input data/synthetic_sessions.csv --source synthetic
.venv\Scripts\python.exe analytics/anomaly.py --input analytics/out/daily_metrics.csv
.venv\Scripts\python.exe analytics/evaluate.py --mode synthetic
```

### 4. Run Tests
```powershell
.venv\Scripts\python.exe -m pytest tests/ -v
```

## Documentation
- [Architecture & Privacy Policy](file:///c:/Users/allan/Documents/Coding/iot/docs/architecture.md)
- [Wokwi Test Scenarios](file:///c:/Users/allan/Documents/Coding/iot/docs/scenarios.md)
- [Test Protocol](file:///c:/Users/allan/Documents/Coding/iot/docs/test-protocol.md)
- [Limitations](file:///c:/Users/allan/Documents/Coding/iot/docs/limitations.md)
