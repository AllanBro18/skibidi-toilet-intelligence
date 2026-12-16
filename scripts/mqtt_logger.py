#!/usr/bin/env python3
"""Subscribe to the public MQTT broker and log Wokwi session events to data/wokwi_sessions.csv."""

from __future__ import annotations

import argparse
import csv
import json
import os
from pathlib import Path
from typing import Any

from dotenv import load_dotenv
import paho.mqtt.client as mqtt


ROOT_DIR = Path(__file__).resolve().parent.parent
CSV_FIELDS = ["device", "start", "duration_s", "confidence", "truncated", "source", "fw"]


def append_session_row(csv_path: Path, payload: dict[str, Any]) -> None:
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    write_header = not csv_path.exists() or csv_path.stat().st_size == 0
    row = {field: payload.get(field, "") for field in CSV_FIELDS}
    with csv_path.open("a", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_FIELDS)
        if write_header:
            writer.writeheader()
        writer.writerow(row)


def run_logger(broker: str, port: int, prefix: str, out_csv: Path) -> None:
    session_topic = f"toilet/{prefix}/+/session"
    status_topic = f"toilet/{prefix}/+/status"

    def on_connect(
        client: mqtt.Client,
        userdata: Any,
        flags: mqtt.ConnectFlags,
        reason_code: mqtt.ReasonCode,
        properties: mqtt.Properties | None,
    ) -> None:
        if reason_code.is_failure:
            print(f"[MQTT] Connection failed: {reason_code}")
            return
        print(f"[MQTT] Connected to {broker}:{port}")
        client.subscribe([(session_topic, 1), (status_topic, 1)])
        print(f"[MQTT] Subscribed to:\n  - {session_topic}\n  - {status_topic}")
        print(f"[CSV]  Logging sessions to {out_csv}\nPress Ctrl+C to stop.")

    def on_message(client: mqtt.Client, userdata: Any, msg: mqtt.MQTTMessage) -> None:
        raw = msg.payload.decode("utf-8", errors="replace")
        try:
            data = json.loads(raw)
        except json.JSONDecodeError:
            print(f"[WARN] Non-JSON message on {msg.topic}: {raw}")
            return

        if msg.topic.endswith("/status"):
            device = data.get("device", "?")
            status = data.get("status", "?")
            mode = data.get("mode", "")
            suffix = f" ({mode})" if mode else ""
            print(f"[STATUS] device={device} status={status}{suffix}")
        elif msg.topic.endswith("/session"):
            append_session_row(out_csv, data)
            print(
                f"[SESSION] device={data.get('device')} start={data.get('start')} "
                f"duration_s={data.get('duration_s')} conf={data.get('confidence')} "
                f"truncated={data.get('truncated')} -> saved"
            )

    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.on_connect = on_connect
    client.on_message = on_message
    client.connect(broker, port, keepalive=60)
    try:
        client.loop_forever()
    except KeyboardInterrupt:
        print("\nStopping MQTT logger.")
        client.disconnect()


def main() -> None:
    load_dotenv(ROOT_DIR / ".env")
    parser = argparse.ArgumentParser(description="Log Wokwi MQTT session events to CSV.")
    parser.add_argument("--broker", default=os.getenv("MQTT_BROKER", "broker.hivemq.com"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MQTT_PORT", "1883")))
    parser.add_argument("--prefix", default=os.getenv("MQTT_TOPIC_PREFIX", ""))
    parser.add_argument("--out", type=Path, default=ROOT_DIR / "data" / "wokwi_sessions.csv")
    args = parser.parse_args()

    if not args.prefix or args.prefix == "REPLACE_WITH_RANDOM_PREFIX":
        raise SystemExit("MQTT_TOPIC_PREFIX is missing. Run `python scripts/init_env.py` or pass --prefix.")

    run_logger(args.broker, args.port, args.prefix, args.out)


if __name__ == "__main__":
    main()
