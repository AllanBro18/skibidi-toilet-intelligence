# Wokwi Test Scenarios

All scenarios assume `DEMO_MODE` is enabled in `firmware/config.h` (`debounce_in = 1 s`, `debounce_out = 1 s`, `min_session = 3 s`, `pir_entry_window = 30 s`). Click `pir1` → **"Simulate Motion"** on entry, hold **Spacebar** for the pushbutton (`btn1`), and click `ultrasonic1` to adjust the distance slider.

| # | Scenario | Steps in Wokwi | Expected Firmware & MQTT Behaviour |
|---|---|---|---|
| 1 | **Normal use** | Trigger **Simulate Motion** on `pir1`, set distance `< 40 cm` and hold **Spacebar** for `5–10 s`, then release Spacebar (or set distance `>= 40 cm`) for `>= 1 s`. | `[PIR] Motion detected`, `[FSM] -> SEATED`, then `[FSM] -> IDLE` and 1 JSON session published (`truncated: false`). |
| 2 | **Short visit** | Set distance `< 40 cm` and hold **Spacebar** for `2 s` (`< 3 s`), then release. | `[FSM] -> SEATED`, then `[FSM] -> IDLE` with **no** MQTT session published (discarded). |
| 3 | **Standing near toilet** | Set distance `< 40 cm` for `10 s` **without** pressing Spacebar. | Stays `IDLE`; **no** session published. |
| 4 | **Long session (`truncated`)** | Hold seated state (`< 40 cm` + Spacebar) for `>= 60 min` (or lower `MAX_SESSION_MS` temporarily for testing). | Emits 1 session at `max_session_ms` with `truncated: true`, enters `WAIT_CLEAR` until unoccupied. |
| 5 | **Rapid repeat visits** | Sit `5 s`, release for `0.4 s` (`< 1 s` debounce out), sit again `3 s`, then release `>= 1 s`. Next, release `>= 2 s` between two `5 s` sits. | First case stays **1 merged session**; second case emits **2 separate sessions**. |
| 6 | **WiFi / MQTT dropout** | Disconnect/interrupt network or stop broker connectivity briefly, complete a visit, then restore. | Session stays in `SessionRingBuffer<16>` and is published with its original `start` timestamp after reconnect. |
