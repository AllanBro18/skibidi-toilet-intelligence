#!/usr/bin/env python3
"""Compute per-device daily metrics and 14-day rolling baselines (source-isolated)."""

from __future__ import annotations

import argparse
from pathlib import Path

import numpy as np
import pandas as pd


ROOT_DIR = Path(__file__).resolve().parent.parent
SHORT_SESSION_MAX_S = 40


def _rolling_mad(series: pd.Series, window: int, min_periods: int) -> pd.Series:
    return series.rolling(window=window, min_periods=min_periods).apply(
        lambda vals: float(np.median(np.abs(vals - np.median(vals)))),
        raw=True,
    )


def compute_baselines(
    sessions_df: pd.DataFrame,
    source: str,
    window_days: int = 14,
    cold_start_days: int = 7,
) -> pd.DataFrame:
    """Aggregate sessions by device/day and compute shifted 14-day rolling baselines."""
    filtered = sessions_df[sessions_df["source"] == source].copy()
    if filtered.empty:
        raise ValueError(f"No session rows found for source='{source}'.")

    filtered["start_dt"] = pd.to_datetime(filtered["start"], format="ISO8601")
    filtered["date"] = filtered["start_dt"].dt.date
    filtered["is_short"] = filtered["duration_s"].astype(float) <= SHORT_SESSION_MAX_S

    daily_frames: list[pd.DataFrame] = []
    for device, grp in filtered.groupby("device", sort=True):
        agg = grp.groupby("date", as_index=True).agg(
            session_count=("duration_s", "count"),
            mean_duration_s=("duration_s", "mean"),
            median_duration_s=("duration_s", "median"),
            max_duration_s=("duration_s", "max"),
            min_confidence=("confidence", "min"),
            short_session_count=("is_short", "sum"),
        )
        full_dates = pd.date_range(agg.index.min(), agg.index.max(), freq="D").date
        agg = agg.reindex(full_dates)
        agg.index.name = "date"
        agg["session_count"] = agg["session_count"].fillna(0).astype(int)
        agg["short_session_count"] = agg["short_session_count"].fillna(0).astype(int)
        agg["device"] = device
        agg["source"] = source

        # Shift by 1 day so the evaluated day never contaminates its own baseline.
        shifted_count = agg["session_count"].shift(1)
        shifted_dur = agg["median_duration_s"].shift(1)

        agg["history_days"] = np.arange(len(agg), dtype=int)
        agg["cold_start"] = agg["history_days"] < cold_start_days

        agg["baseline_count_mean"] = shifted_count.rolling(window=window_days, min_periods=1).mean()
        agg["baseline_count_std"] = shifted_count.rolling(window=window_days, min_periods=2).std(ddof=0)
        agg["baseline_count_median"] = shifted_count.rolling(window=window_days, min_periods=1).median()
        agg["baseline_count_mad"] = _rolling_mad(shifted_count, window=window_days, min_periods=1)

        agg["baseline_dur_mean"] = shifted_dur.rolling(window=window_days, min_periods=1).mean()
        agg["baseline_dur_std"] = shifted_dur.rolling(window=window_days, min_periods=2).std(ddof=0)
        agg["baseline_dur_median"] = shifted_dur.rolling(window=window_days, min_periods=1).median()
        agg["baseline_dur_mad"] = _rolling_mad(shifted_dur.dropna(), window=window_days, min_periods=1).reindex(
            agg.index
        )

        daily_frames.append(agg.reset_index())

    result = pd.concat(daily_frames, ignore_index=True)
    result["date"] = result["date"].astype(str)
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description="Compute rolling 14-day personal baselines.")
    parser.add_argument("--input", type=Path, default=ROOT_DIR / "data" / "synthetic_sessions.csv")
    parser.add_argument("--source", choices=["synthetic", "wokwi"], default="synthetic")
    parser.add_argument("--window-days", type=int, default=14)
    parser.add_argument("--cold-start-days", type=int, default=7)
    parser.add_argument("--out", type=Path, default=ROOT_DIR / "analytics" / "out" / "daily_metrics.csv")
    args = parser.parse_args()

    sessions_df = pd.read_csv(args.input)
    daily_df = compute_baselines(
        sessions_df,
        source=args.source,
        window_days=args.window_days,
        cold_start_days=args.cold_start_days,
    )
    args.out.parent.mkdir(parents=True, exist_ok=True)
    daily_df.to_csv(args.out, index=False)
    print(f"Wrote {len(daily_df)} daily baseline rows (source={args.source}) -> {args.out}")


if __name__ == "__main__":
    main()
