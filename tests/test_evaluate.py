import pandas as pd

from analytics.evaluate import evaluate_synthetic, evaluate_wokwi


def test_evaluate_wokwi_matching_and_mae() -> None:
    gt = pd.DataFrame(
        [
            {"start": "2026-12-16T12:00:00+07:00", "end": "2026-12-16T12:01:00+07:00", "scenario": "normal"},
            {"start": "2026-12-16T12:10:00+07:00", "end": "2026-12-16T12:12:00+07:00", "scenario": "missed"},
        ]
    )
    det = pd.DataFrame(
        [
            {"device": "toilet-01", "start": "2026-12-16T12:00:05+07:00", "duration_s": 65, "confidence": 1.0, "truncated": False, "source": "wokwi", "fw": "0.1.0"},
            {"device": "toilet-01", "start": "2026-12-16T12:30:00+07:00", "duration_s": 40, "confidence": 1.0, "truncated": False, "source": "wokwi", "fw": "0.1.0"},
        ]
    )
    res = evaluate_wokwi(gt, det, tolerance_s=30.0)
    assert res["tp"] == 1
    assert res["fp"] == 1
    assert res["fn"] == 1
    assert res["duration_mae_s"] == 5.0
    assert res["precision"] == 0.5
    assert res["recall"] == 0.5


def test_evaluate_synthetic_episode_delay() -> None:
    labels = pd.DataFrame(
        [
            {"date": "2026-10-01", "anomaly_type": "normal", "is_anomaly": False},
            {"date": "2026-10-02", "anomaly_type": "frequency_spike", "is_anomaly": True},
            {"date": "2026-10-03", "anomaly_type": "frequency_spike", "is_anomaly": True},
        ]
    )
    anomalies = pd.DataFrame(
        [
            {"date": "2026-10-01", "is_anomaly": False},
            {"date": "2026-10-02", "is_anomaly": False},
            {"date": "2026-10-03", "is_anomaly": True},
        ]
    )
    res = evaluate_synthetic(anomalies, labels)
    assert res["tp"] == 1
    assert res["fn"] == 1
    assert res["fp"] == 0
    assert res["mean_detection_delay_days"] == 1.0
