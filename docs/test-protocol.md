# Test Protocol

## 1. Environment Initialization
```powershell
python scripts/init_env.py
uv sync
```

## 2. Live Wokwi Simulation & MQTT Capture
1. Start the local MQTT-to-CSV logger:
   ```powershell
   .venv\Scripts\python.exe scripts/mqtt_logger.py
   ```
2. Open [Wokwi](https://wokwi.com/) → **New Project** → **ESP32** and upload:
   - `firmware/sketch.ino`, `firmware/config.h`, `firmware/session_detector.h`, `firmware/secrets.h`, `firmware/diagram.json`, `firmware/libraries.txt`.
3. Run the scenarios in [scenarios.md](file:///c:/Users/allan/Documents/Coding/iot/docs/scenarios.md) and record actual start/end timestamps in `data/wokwi_ground_truth.csv` (using `data/wokwi_ground_truth_template.csv` as a template).
4. Evaluate Wokwi session detection:
   ```powershell
   .venv\Scripts\python.exe analytics/evaluate.py --mode wokwi
   ```

## 3. Synthetic Data, Analytics & Evaluation
```powershell
.venv\Scripts\python.exe analytics/synthetic/generate.py --days 60 --seed 1 --out csv
.venv\Scripts\python.exe analytics/baseline.py --input data/synthetic_sessions.csv --source synthetic
.venv\Scripts\python.exe analytics/anomaly.py --input analytics/out/daily_metrics.csv
.venv\Scripts\python.exe analytics/evaluate.py --mode synthetic
```

## 4. Automated Unit Tests
```powershell
.venv\Scripts\python.exe -m pytest tests/ -v
```
*(Optional, if Docker Desktop or `g++` is running)*:
```powershell
docker run --rm -v "${PWD}:/work" -w /work gcc:14 sh -c "g++ -std=c++17 -Wall -Wextra -Werror -Ifirmware tests/test_session_detector.cpp -o /tmp/test_detector && /tmp/test_detector"
```
