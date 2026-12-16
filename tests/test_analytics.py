from datetime import date

import pandas as pd
import pytest

from analytics.anomaly import detect_anomalies
from analytics.baseline import compute_baselines
from analytics.synthetic.generate import default_anomaly_plan, generate_dataset


def test_generate_reproducible_and_source_tagged() -> None:
    plan = default_anomaly_plan(60)
    s1, l1 = generate_dataset(60, seed=1, anomaly_plan=plan, start_date=date(2026, 10, 1))
    s2, l2 = generate_dataset(60, seed=1, anomaly_plan=plan, start_date=date(2026, 10, 1))
    assert s1 == s2
    assert l1 == l2
    assert len(l1) == 60
    assert all(row["source"] == "synthetic" for row in s1)


def test_baseline_source_isolation_and_zero_day_fill() -> None:
    df = pd.DataFrame(
        [
            {"device": "toilet-01", "start": "2026-10-01T08:00:00+07:00", "duration_s": 200, "confidence": 0.95, "truncated": False, "source": "synthetic", "fw": "0.1.0"},
            {"device": "toilet-01", "start": "2026-10-03T08:00:00+07:00", "duration_s": 220, "confidence": 0.95, "truncated": False, "source": "synthetic", "fw": "0.1.0"},
            {"device": "toilet-01", "start": "2026-10-02T08:00:00+07:00", "duration_s": 9999, "confidence": 0.95, "truncated": False, "source": "wokwi", "fw": "0.1.0"},
        ]
    )
    daily = compute_baselines(df, source="synthetic")
    assert len(daily) == 3
    day2 = daily[daily["date"] == "2026-10-02"].iloc[0]
    assert day2["session_count"] == 0  # wokwi row excluded, zero-session day filled


def test_baseline_missing_source_raises() -> None:
    df = pd.DataFrame(
        [{"device": "toilet-01", "start": "2026-10-01T08:00:00+07:00", "duration_s": 200, "confidence": 0.95, "truncated": False, "source": "synthetic", "fw": "0.1.0"}]
    )
    with pytest.raises(ValueError):
        compute_baselines(df, source="wokwi")


def test_cold_start_suppresses_alerts_and_no_medical_terms() -> None:
    plan = default_anomaly_plan(60)
    sessions, _ = generate_dataset(60, seed=1, anomaly_plan=plan)
    daily = compute_baselines(pd.DataFrame(sessions), source="synthetic")
    anomalies = detect_anomalies(daily)

    cold = anomalies[anomalies["cold_start"]]
    assert len(cold) == 7
    assert not cold["is_anomaly"].any()

    flagged = anomalies[anomalies["is_anomaly"]]
    assert len(flagged) >= 5
    forbidden = ("constipation", "diarrhea", "diagnos", "disease", "illness")
    for reason in anomalies["reason"]:
        lower = reason.lower()
        assert not any(term in lower for term in forbidden)
