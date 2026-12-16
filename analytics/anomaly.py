#!/usr/bin/env python3
"""Detect deviations from per-device rolling baselines (non-diagnostic pattern monitor)."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path

import pandas as pd


ROOT_DIR = Path(__file__).resolve().parent.parent


@dataclass(frozen=True)
class AnomalyConfig:
    count_z_thresh: float = 2.5
    dur_z_thresh: float = 2.5
    min_count_std: float = 0.5
    min_dur_std_s: float = 30.0
    fault_short_count_thresh: int = 5
    zero_day_min_baseline: float = 1.4


def detect_anomalies(daily_df: pd.DataFrame, cfg: AnomalyConfig = AnomalyConfig()) -> pd.DataFrame:
    """Flag days where daily count or session duration deviates from the 14-day baseline."""
    df = daily_df.copy()
    is_anomaly_list: list[bool] = []
    count_z_list: list[float] = []
    dur_z_list: list[float] = []
    reasons: list[str] = []

    for row in df.itertuples(index=False):
        if bool(row.cold_start):
            is_anomaly_list.append(False)
            count_z_list.append(0.0)
            dur_z_list.append(0.0)
            reasons.append("cold start (< 7 days history); alerts suppressed")
            continue

        c_std = max(float(row.baseline_count_std) if pd.notna(row.baseline_count_std) else 0.0, cfg.min_count_std)
        c_mean = float(row.baseline_count_mean) if pd.notna(row.baseline_count_mean) else 0.0
        count_z = (float(row.session_count) - c_mean) / c_std

        dur_z = 0.0
        if int(row.session_count) > 0 and pd.notna(row.median_duration_s) and pd.notna(row.baseline_dur_mean):
            d_std = max(float(row.baseline_dur_std) if pd.notna(row.baseline_dur_std) else 0.0, cfg.min_dur_std_s)
            dur_z = (float(row.median_duration_s) - float(row.baseline_dur_mean)) / d_std

        flags: list[str] = []
        if int(row.short_session_count) >= cfg.fault_short_count_thresh:
            flags.append("burst of very short sessions")
        if int(row.session_count) == 0 and c_mean >= cfg.zero_day_min_baseline:
            flags.append("zero-session day")
        if count_z >= cfg.count_z_thresh:
            flags.append("daily session count above 14-day baseline")
        elif count_z <= -cfg.count_z_thresh and "zero-session day" not in flags:
            flags.append("daily session count below 14-day baseline")
        if dur_z >= cfg.dur_z_thresh:
            flags.append("session duration longer than 14-day baseline")
        elif dur_z <= -cfg.dur_z_thresh and "burst of very short sessions" not in flags:
            flags.append("session duration shorter than 14-day baseline")

        is_anom = len(flags) > 0
        is_anomaly_list.append(is_anom)
        count_z_list.append(round(count_z, 3))
        dur_z_list.append(round(dur_z, 3))
        if is_anom:
            reasons.append("pattern deviates from baseline: " + "; ".join(flags))
        else:
            reasons.append("within baseline")

    df["count_z"] = count_z_list
    df["dur_z"] = dur_z_list
    df["is_anomaly"] = is_anomaly_list
    df["reason"] = reasons
    return df


def main() -> None:
    parser = argparse.ArgumentParser(description="Detect baseline pattern deviations on daily metrics.")
    parser.add_argument("--input", type=Path, default=ROOT_DIR / "analytics" / "out" / "daily_metrics.csv")
    parser.add_argument("--count-z", type=float, default=2.5)
    parser.add_argument("--dur-z", type=float, default=2.5)
    parser.add_argument("--out", type=Path, default=ROOT_DIR / "analytics" / "out" / "anomalies.csv")
    parser.add_argument("--meta", type=Path, default=ROOT_DIR / "analytics" / "out" / "run_metadata.json")
    args = parser.parse_args()

    cfg = AnomalyConfig(count_z_thresh=args.count_z, dur_z_thresh=args.dur_z)
    daily_df = pd.read_csv(args.input)
    result_df = detect_anomalies(daily_df, cfg)

    args.out.parent.mkdir(parents=True, exist_ok=True)
    result_df.to_csv(args.out, index=False)

    flagged = result_df[result_df["is_anomaly"]]
    meta = {
        "input": str(args.input),
        "output": str(args.out),
        "total_days": int(len(result_df)),
        "flagged_days": int(len(flagged)),
        "parameters": asdict(cfg),
    }
    args.meta.write_text(json.dumps(meta, indent=2), encoding="utf-8")

    print(f"Evaluated {len(result_df)} days; flagged {len(flagged)} anomaly days -> {args.out}")
    for row in flagged.itertuples(index=False):
        print(f"  [{row.date}] {row.device}: {row.reason}")


if __name__ == "__main__":
    main()
