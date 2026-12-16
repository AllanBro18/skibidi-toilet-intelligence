#!/usr/bin/env python3
"""Evaluate Wokwi session detection and synthetic anomaly detection separately."""

from __future__ import annotations

import argparse
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Any

import pandas as pd


ROOT_DIR = Path(__file__).resolve().parent.parent


@dataclass
class ClassificationMetrics:
    tp: int
    fp: int
    fn: int
    precision: float
    recall: float
    f1: float


def _compute_prf(tp: int, fp: int, fn: int) -> ClassificationMetrics:
    precision = tp / (tp + fp) if (tp + fp) > 0 else 0.0
    recall = tp / (tp + fn) if (tp + fn) > 0 else 0.0
    f1 = (2 * precision * recall / (precision + recall)) if (precision + recall) > 0 else 0.0
    return ClassificationMetrics(
        tp=tp,
        fp=fp,
        fn=fn,
        precision=round(precision, 4),
        recall=round(recall, 4),
        f1=round(f1, 4),
    )


def evaluate_wokwi(
    ground_truth_df: pd.DataFrame,
    detected_df: pd.DataFrame,
    tolerance_s: float = 30.0,
) -> dict[str, Any]:
    """Match detected Wokwi sessions 1-to-1 against ground-truth start/end intervals."""
    det = detected_df.copy()
    if "source" in det.columns:
        det = det[det["source"] == "wokwi"].copy()

    gt = ground_truth_df.copy()
    gt["start_dt"] = pd.to_datetime(gt["start"], format="ISO8601")
    gt["end_dt"] = pd.to_datetime(gt["end"], format="ISO8601")
    gt["gt_duration_s"] = (gt["end_dt"] - gt["start_dt"]).dt.total_seconds()

    det["start_dt"] = pd.to_datetime(det["start"], format="ISO8601")
    det["duration_s"] = det["duration_s"].astype(float)

    # Sort all candidate (gt_idx, det_idx) pairs within tolerance by start time difference.
    candidates: list[tuple[float, int, int]] = []
    for gi, grow in gt.iterrows():
        for di, drow in det.iterrows():
            diff_s = abs((drow["start_dt"] - grow["start_dt"]).total_seconds())
            if diff_s <= tolerance_s:
                candidates.append((diff_s, int(gi), int(di)))
    candidates.sort(key=lambda item: item[0])

    matched_gt: set[int] = set()
    matched_det: set[int] = set()
    abs_dur_errors: list[float] = []

    for _, gi, di in candidates:
        if gi in matched_gt or di in matched_det:
            continue
        matched_gt.add(gi)
        matched_det.add(di)
        abs_dur_errors.append(abs(float(det.loc[di, "duration_s"]) - float(gt.loc[gi, "gt_duration_s"])))

    tp = len(matched_gt)
    fn = len(gt) - tp
    fp = len(det) - tp
    metrics = _compute_prf(tp, fp, fn)
    mae_s = round(sum(abs_dur_errors) / len(abs_dur_errors), 2) if abs_dur_errors else None

    return {
        "evaluation": "wokwi_session_detection",
        "tolerance_s": tolerance_s,
        "ground_truth_count": int(len(gt)),
        "detected_count": int(len(det)),
        "duration_mae_s": mae_s,
        **asdict(metrics),
    }


def evaluate_synthetic(
    anomalies_df: pd.DataFrame,
    labels_df: pd.DataFrame,
) -> dict[str, Any]:
    """Score detected anomaly days against synthetic ground-truth labels and compute detection delay."""
    merged = pd.merge(
        labels_df[["date", "anomaly_type", "is_anomaly"]].rename(columns={"is_anomaly": "y_true"}),
        anomalies_df[["date", "is_anomaly"]].rename(columns={"is_anomaly": "y_pred"}),
        on="date",
        how="inner",
    ).sort_values("date")

    y_true = merged["y_true"].astype(bool)
    y_pred = merged["y_pred"].astype(bool)

    tp = int((y_true & y_pred).sum())
    fp = int((~y_true & y_pred).sum())
    fn = int((y_true & ~y_pred).sum())
    metrics = _compute_prf(tp, fp, fn)

    # Compute detection delay (in days) for each contiguous ground-truth anomaly episode.
    episodes: list[dict[str, Any]] = []
    merged["dt"] = pd.to_datetime(merged["date"])
    in_ep = False
    ep_rows: list[Any] = []
    prev_type = ""
    for row in merged.itertuples(index=False):
        if row.y_true and (not in_ep or row.anomaly_type != prev_type):
            if ep_rows:
                episodes.append(_summarize_episode(ep_rows))
            in_ep = True
            ep_rows = [row]
            prev_type = row.anomaly_type
        elif row.y_true and in_ep:
            ep_rows.append(row)
        else:
            if ep_rows:
                episodes.append(_summarize_episode(ep_rows))
                ep_rows = []
            in_ep = False
            prev_type = ""
    if ep_rows:
        episodes.append(_summarize_episode(ep_rows))

    detected_delays = [ep["delay_days"] for ep in episodes if ep["delay_days"] is not None]
    mean_delay = round(sum(detected_delays) / len(detected_delays), 2) if detected_delays else None

    return {
        "evaluation": "synthetic_anomaly_detection",
        "evaluated_days": int(len(merged)),
        "mean_detection_delay_days": mean_delay,
        "episodes": episodes,
        **asdict(metrics),
    }


def _summarize_episode(rows: list[Any]) -> dict[str, Any]:
    start_dt = rows[0].dt
    flagged = [r.dt for r in rows if r.y_pred]
    delay_days = int((flagged[0] - start_dt).days) if flagged else None
    return {
        "anomaly_type": rows[0].anomaly_type,
        "start_date": rows[0].date,
        "length_days": len(rows),
        "detected": delay_days is not None,
        "delay_days": delay_days,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description="Evaluate Wokwi session detection and synthetic anomaly detection.")
    parser.add_argument("--mode", choices=["wokwi", "synthetic", "both"], default="synthetic")
    parser.add_argument("--wokwi-gt", type=Path, default=ROOT_DIR / "data" / "wokwi_ground_truth.csv")
    parser.add_argument("--wokwi-detected", type=Path, default=ROOT_DIR / "data" / "wokwi_sessions.csv")
    parser.add_argument("--tolerance-s", type=float, default=30.0)
    parser.add_argument("--anomalies", type=Path, default=ROOT_DIR / "analytics" / "out" / "anomalies.csv")
    parser.add_argument("--labels", type=Path, default=ROOT_DIR / "data" / "synthetic_labels.csv")
    parser.add_argument("--report", type=Path, default=ROOT_DIR / "analytics" / "out" / "evaluation_report.json")
    args = parser.parse_args()

    results: dict[str, Any] = {}

    if args.mode in ("wokwi", "both"):
        gt_df = pd.read_csv(args.wokwi_gt)
        det_df = pd.read_csv(args.wokwi_detected)
        wokwi_res = evaluate_wokwi(gt_df, det_df, tolerance_s=args.tolerance_s)
        results["wokwi"] = wokwi_res
        print("\n=== Evaluation 1: Wokwi Session Detection ===")
        print(
            f"Precision={wokwi_res['precision']:.3f}  Recall={wokwi_res['recall']:.3f}  "
            f"F1={wokwi_res['f1']:.3f}  Duration MAE={wokwi_res['duration_mae_s']} s "
            f"(TP={wokwi_res['tp']}, FP={wokwi_res['fp']}, FN={wokwi_res['fn']})"
        )

    if args.mode in ("synthetic", "both"):
        anom_df = pd.read_csv(args.anomalies)
        labels_df = pd.read_csv(args.labels)
        syn_res = evaluate_synthetic(anom_df, labels_df)
        results["synthetic"] = syn_res
        print("\n=== Evaluation 2: Synthetic Anomaly Detection ===")
        print(
            f"Precision={syn_res['precision']:.3f}  Recall={syn_res['recall']:.3f}  "
            f"F1={syn_res['f1']:.3f}  Mean Delay={syn_res['mean_detection_delay_days']} days "
            f"(TP={syn_res['tp']}, FP={syn_res['fp']}, FN={syn_res['fn']})"
        )
        for ep in syn_res["episodes"]:
            print(
                f"  - {ep['anomaly_type']} ({ep['start_date']}, {ep['length_days']}d): "
                f"detected={ep['detected']}, delay_days={ep['delay_days']}"
            )

    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(results, indent=2), encoding="utf-8")
    print(f"\nSaved evaluation report -> {args.report}")


if __name__ == "__main__":
    main()
