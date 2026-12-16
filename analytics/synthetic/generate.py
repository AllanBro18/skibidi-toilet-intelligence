#!/usr/bin/env python3
"""Generate reproducible synthetic toilet-seating sessions and anomaly labels.

All parameters are configurable simulation defaults, NOT clinical values.
"""

from __future__ import annotations

import argparse
import csv
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path
import random
from typing import Any

from dotenv import load_dotenv
import paho.mqtt.client as mqtt


ROOT_DIR = Path(__file__).resolve().parent.parent.parent
TZ_WIB = timezone(timedelta(hours=7))

SESSION_FIELDS = ["device", "start", "duration_s", "confidence", "truncated", "source", "fw"]
LABEL_FIELDS = ["date", "anomaly_type", "is_anomaly"]


@dataclass(frozen=True)
class AnomalyWindow:
    start_day: int
    days: int
    anomaly_type: str


def default_anomaly_plan(total_days: int) -> list[AnomalyWindow]:
    """Return a default multi-type anomaly schedule after the 14-day baseline window."""
    if total_days < 20:
        return []
    candidates = [
        AnomalyWindow(start_day=17, days=3, anomaly_type="frequency_spike"),
        AnomalyWindow(start_day=26, days=1, anomaly_type="zero_sessions_day"),
        AnomalyWindow(start_day=32, days=3, anomaly_type="long_sessions"),
        AnomalyWindow(start_day=41, days=2, anomaly_type="sensor_fault_burst"),
        AnomalyWindow(start_day=50, days=3, anomaly_type="frequency_drop"),
    ]
    return [w for w in candidates if w.start_day < total_days]


def load_anomaly_plan(plan_arg: str, total_days: int) -> list[AnomalyWindow]:
    if plan_arg == "default":
        return default_anomaly_plan(total_days)
    if plan_arg == "none":
        return []
    raw = json.loads(Path(plan_arg).read_text(encoding="utf-8"))
    return [AnomalyWindow(**item) for item in raw]


def _sample_session_time(rng: random.Random, day: date) -> datetime:
    # Morning peak (06:00-09:30) with 55% weight; daytime/evening (10:00-22:30) with 45%.
    if rng.random() < 0.55:
        hour_float = rng.uniform(6.0, 9.5)
    else:
        hour_float = rng.uniform(10.0, 22.5)
    seconds_in_day = int(hour_float * 3600)
    return datetime(day.year, day.month, day.day, tzinfo=TZ_WIB) + timedelta(seconds=seconds_in_day)


def _generate_day_sessions(
    rng: random.Random,
    day: date,
    anomaly_type: str,
    device: str,
) -> list[dict[str, Any]]:
    if anomaly_type == "zero_sessions_day":
        return []

    if anomaly_type == "frequency_spike":
        count = rng.randint(6, 9)
    elif anomaly_type == "frequency_drop":
        count = rng.choices([0, 1], weights=[0.7, 0.3])[0]
    elif anomaly_type == "sensor_fault_burst":
        count = rng.randint(8, 13)
    else:
        count = rng.choices([1, 2, 3], weights=[0.30, 0.50, 0.20])[0]

    times = sorted(_sample_session_time(rng, day) for _ in range(count))
    sessions: list[dict[str, Any]] = []

    for ts in times:
        if anomaly_type == "long_sessions":
            duration_s = int(rng.uniform(900, 2100))
            confidence = round(rng.uniform(0.88, 1.00), 2)
        elif anomaly_type == "sensor_fault_burst":
            duration_s = rng.randint(20, 35)
            confidence = round(rng.uniform(0.45, 0.65), 2)
        else:
            raw_dur = rng.lognormvariate(math.log(240.0), 0.40)
            duration_s = max(25, min(1800, int(round(raw_dur))))
            confidence = round(rng.uniform(0.88, 1.00), 2)

        sessions.append(
            {
                "device": device,
                "start": ts.isoformat(),
                "duration_s": duration_s,
                "confidence": confidence,
                "truncated": False,
                "source": "synthetic",
                "fw": "0.1.0",
            }
        )
    return sessions


def generate_dataset(
    days: int,
    seed: int,
    anomaly_plan: list[AnomalyWindow],
    device: str = "toilet-01",
    start_date: date = date(2026, 10, 1),
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    rng = random.Random(seed)
    day_anomaly: dict[int, str] = {}
    for window in anomaly_plan:
        for offset in range(window.days):
            idx = window.start_day + offset
            if 0 <= idx < days:
                day_anomaly[idx] = window.anomaly_type

    sessions: list[dict[str, Any]] = []
    labels: list[dict[str, Any]] = []

    for idx in range(days):
        current_day = start_date + timedelta(days=idx)
        anom = day_anomaly.get(idx, "normal")
        labels.append(
            {
                "date": current_day.isoformat(),
                "anomaly_type": anom,
                "is_anomaly": anom != "normal",
            }
        )
        sessions.extend(_generate_day_sessions(rng, current_day, anom, device))

    return sessions, labels


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


def publish_mqtt(
    sessions: list[dict[str, Any]],
    broker: str,
    port: int,
    prefix: str,
) -> None:
    client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
    client.connect(broker, port, keepalive=60)
    client.loop_start()
    try:
        for row in sessions:
            topic = f"toilet/{prefix}/{row['device']}/session"
            info = client.publish(topic, json.dumps(row), qos=1)
            info.wait_for_publish(timeout=5.0)
    finally:
        client.loop_stop()
        client.disconnect()


def main() -> None:
    load_dotenv(ROOT_DIR / ".env")
    parser = argparse.ArgumentParser(description="Generate synthetic toilet-seating sessions and labels.")
    parser.add_argument("--days", type=int, default=60)
    parser.add_argument("--seed", type=int, default=1)
    parser.add_argument("--anomaly-plan", default="default", help="'default', 'none', or path to JSON plan")
    parser.add_argument("--out", choices=["csv", "mqtt", "both"], default="csv")
    parser.add_argument("--device", default="toilet-01")
    parser.add_argument("--start-date", default="2026-10-01")
    parser.add_argument("--out-dir", type=Path, default=ROOT_DIR / "data")
    parser.add_argument("--broker", default=os.getenv("MQTT_BROKER", "broker.hivemq.com"))
    parser.add_argument("--port", type=int, default=int(os.getenv("MQTT_PORT", "1883")))
    parser.add_argument("--prefix", default=os.getenv("MQTT_TOPIC_PREFIX", ""))
    args = parser.parse_args()

    plan = load_anomaly_plan(args.anomaly_plan, args.days)
    sessions, labels = generate_dataset(
        days=args.days,
        seed=args.seed,
        anomaly_plan=plan,
        device=args.device,
        start_date=date.fromisoformat(args.start_date),
    )

    if args.out in ("csv", "both"):
        sessions_path = args.out_dir / "synthetic_sessions.csv"
        labels_path = args.out_dir / "synthetic_labels.csv"
        write_csv(sessions_path, SESSION_FIELDS, sessions)
        write_csv(labels_path, LABEL_FIELDS, labels)
        print(f"Wrote {len(sessions)} sessions -> {sessions_path}")
        print(f"Wrote {len(labels)} daily labels -> {labels_path}")

    if args.out in ("mqtt", "both"):
        if not args.prefix or args.prefix == "REPLACE_WITH_RANDOM_PREFIX":
            raise SystemExit("MQTT_TOPIC_PREFIX missing; run `python scripts/init_env.py` or pass --prefix.")
        publish_mqtt(sessions, args.broker, args.port, args.prefix)
        print(f"Published {len(sessions)} synthetic sessions to {args.broker}:{args.port}")


if __name__ == "__main__":
    main()
