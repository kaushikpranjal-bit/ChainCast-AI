"""Unit tests for the forecasting engine."""

from datetime import date

import numpy as np
import pandas as pd
import pytest

from app.services import forecasting


def series(values, start="2026-01-05"):  # a Monday
    return pd.Series(values, index=pd.date_range(start, periods=len(values), freq="D"), dtype=float)


def test_constant_series_forecasts_the_constant():
    s = series([10.0] * 120)
    point, _ = forecasting.fit(s).predict(14)
    assert np.allclose(point, 10.0, atol=0.2)


def test_weekly_seasonality_is_captured():
    pattern = [5, 5, 5, 5, 5, 15, 15]  # weekend peak
    s = series(pattern * 16)
    model = forecasting.fit(s)
    assert model.seasonal[5] > model.seasonal[0] * 1.5
    point, _ = model.predict(7)
    next_days = [(model.last_date.toordinal() + i + 1) for i in range(7)]
    weekend = [p for p, d in zip(point, next_days) if date.fromordinal(d).weekday() >= 5]
    weekday = [p for p, d in zip(point, next_days) if date.fromordinal(d).weekday() < 5]
    assert min(weekend) > max(weekday)


def test_upward_trend_produces_higher_forecast_than_recent_mean():
    s = series(np.linspace(5, 30, 150))
    point, _ = forecasting.fit(s).predict(14)
    assert point.mean() > s.iloc[-28:].mean()


def test_trend_is_damped():
    s = series(np.linspace(5, 30, 150))
    point, _ = forecasting.fit(s).predict(90)
    early_slope = point[10] - point[0]
    late_slope = point[89] - point[79]
    assert late_slope < early_slope


def test_forecast_never_negative():
    s = series(np.linspace(30, 0, 120))
    payload = forecasting.forecast(s, 60)
    assert all(p["forecast"] >= 0 and p["lower"] >= 0 for p in payload["forecast"])


def test_interval_contains_point_and_widens():
    rng = np.random.default_rng(1)
    s = series(rng.poisson(8, 200))
    payload = forecasting.forecast(s, 30)
    first, last = payload["forecast"][0], payload["forecast"][-1]
    for p in payload["forecast"]:
        assert p["lower"] <= p["forecast"] <= p["upper"]
    # Compare same weekday to remove the seasonal factor.
    width = lambda p: p["upper"] - p["lower"]  # noqa: E731
    assert width(payload["forecast"][28]) >= width(first) - 1e-9
    assert len(payload["forecast"]) == 30
    assert last["date"] > first["date"]


def test_all_zero_series():
    s = series([0.0] * 60)
    payload = forecasting.forecast(s, 14)
    assert payload["total_forecast"] == 0
    assert payload["accuracy"]["wape"] is None  # no actual demand to measure against
    assert forecasting.demand_profile(s) == (0.0, 0.0)


def test_short_history_is_rejected():
    with pytest.raises(ValueError):
        forecasting.forecast(series([1.0] * 5), 7)


def test_backtest_needs_enough_history():
    assert forecasting.backtest(series([3.0] * 30))["wape"] is None


def test_backtest_beats_or_matches_naive_on_smooth_seasonal_data():
    rng = np.random.default_rng(7)
    pattern = np.array([8, 9, 10, 10, 12, 16, 11], dtype=float)
    s = series(np.tile(pattern, 30) + rng.normal(0, 0.5, 210))
    acc = forecasting.backtest(s)
    assert acc["wape"] is not None and acc["wape"] < 0.15
    assert acc["wape"] <= acc["baseline_wape"] + 0.02


def test_fit_rejects_empty():
    with pytest.raises(ValueError):
        forecasting.fit(pd.Series(dtype=float))


def test_demand_profile_returns_rate_and_std():
    rng = np.random.default_rng(3)
    s = series(rng.poisson(12, 180))
    rate, std = forecasting.demand_profile(s)
    assert 9 < rate < 15
    assert 1 < std < 6
