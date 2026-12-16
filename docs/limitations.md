# Limitations

1. **Simulation-based validation only:** All device testing was performed in the Wokwi ESP32 simulator. There is no physical hardware, real ultrasonic multipath/clothing noise, seat-mounting variation, or multi-user household interference.
2. **Assumed synthetic patterns:** The synthetic generator uses configurable simulation defaults (1–3 sessions/day, morning peak, log-normal durations), not clinical ground truth. Passing anomaly detection demonstrates that the pipeline works on synthetic shifts, not that it detects real health conditions.
3. **Not a medical or diagnostic tool:** The system only measures seating frequency and duration. It cannot assess stool consistency, hydration, or any medical state. Outputs strictly report whether a `"pattern deviates from baseline"`, never medical diagnoses.
4. **Public MQTT broker constraint:** `broker.hivemq.com:1883` is used solely because Wokwi's simulated WiFi cannot reach a local Mosquitto broker without a paid Private Gateway. Only non-personal, simulated data is ever published.
