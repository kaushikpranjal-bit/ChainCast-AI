"""Demand forecasting.

Model: day-of-week seasonal indices combined with damped-trend Holt exponential
smoothing on the deseasonalised series. It is fast, needs no training step,
behaves well on short or sparse histories, and every component can be explained
to a planner. Accuracy is reported from a hold-out backtest against a seasonal
naive baseline (repeat last week), so users can judge whether to trust it.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np
import pandas as pd

ALPHA = 0.25  # level smoothing
BETA = 0.05  # trend smoothing
PHI = 0.90  # trend damping
Z_80 = 1.2816  # two-sided 80% prediction interval
BACKTEST_DAYS = 28
MIN_HISTORY_DAYS = 14


@dataclass
class FittedModel:
    level: float
    trend: float
    seasonal: np.ndarray  # 7 multiplicative indices, Monday=0
    residual_std: float
    last_date: date

    def predict(self, horizon: int) -> tuple[np.ndarray, np.ndarray]:
        """Point forecast and per-step standard error for `horizon` days ahead."""
        steps = np.arange(1, horizon + 1)
        damp = np.array([PHI * (1 - PHI**h) / (1 - PHI) for h in steps])
        base = np.maximum(self.level + damp * self.trend, 0.0)
        weekdays = [(self.last_date + timedelta(days=int(h))).weekday() for h in steps]
        point = base * self.seasonal[weekdays]
        stderr = self.residual_std * np.sqrt(1 + (steps - 1) * ALPHA**2) * self.seasonal[weekdays]
        return point, stderr


def _seasonal_indices(series: pd.Series) -> np.ndarray:
    """Multiplicative weekday indices from the most recent 12 weeks."""
    recent = series.iloc[-84:]
    if recent.sum() <= 0 or len(recent) < 14:
        return np.ones(7)
    by_day = recent.groupby(recent.index.day_of_week).mean()
    overall = recent.mean()
    idx = np.ones(7)
    for weekday, value in by_day.items():
        idx[int(weekday)] = value / overall if overall > 0 else 1.0
    # Shrink towards 1 to avoid overreacting to noise in sparse series.
    idx = 0.7 * idx + 0.3
    return idx / idx.mean()


def fit(series: pd.Series) -> FittedModel:
    """Fit the model to a zero-filled daily series indexed by date."""
    if len(series) == 0:
        raise ValueError("Cannot fit an empty series")
    seasonal = _seasonal_indices(series)
    values = series.to_numpy(dtype=float)
    weekdays = series.index.day_of_week.to_numpy()
    deseason = values / seasonal[weekdays]

    warmup = min(14, len(deseason))
    level = float(deseason[:warmup].mean())
    trend = 0.0
    residuals: list[float] = []
    for t in range(warmup, len(deseason)):
        expected = level + PHI * trend
        residuals.append(values[t] - max(expected, 0.0) * seasonal[weekdays[t]])
        prev_level = level
        level = ALPHA * deseason[t] + (1 - ALPHA) * expected
        trend = BETA * (level - prev_level) + (1 - BETA) * PHI * trend

    recent_resid = np.array(residuals[-56:]) if residuals else np.array([0.0])
    residual_std = float(np.std(recent_resid)) if len(recent_resid) > 1 else float(values.std())
    return FittedModel(
        level=max(level, 0.0),
        trend=trend,
        seasonal=seasonal,
        residual_std=residual_std,
        last_date=series.index[-1].date(),
    )


def _wape(actual: np.ndarray, predicted: np.ndarray) -> float | None:
    total = float(np.abs(actual).sum())
    if total == 0:
        return None
    return float(np.abs(actual - predicted).sum() / total)


def backtest(series: pd.Series) -> dict:
    """Compare model vs seasonal-naive on the last BACKTEST_DAYS of history."""
    if len(series) < BACKTEST_DAYS + MIN_HISTORY_DAYS:
        return {"wape": None, "baseline_wape": None, "holdout_days": 0}
    train, test = series.iloc[:-BACKTEST_DAYS], series.iloc[-BACKTEST_DAYS:]
    model = fit(train)
    predicted, _ = model.predict(BACKTEST_DAYS)
    last_week = train.iloc[-7:].to_numpy(dtype=float)
    naive = np.tile(last_week, BACKTEST_DAYS // 7 + 1)[:BACKTEST_DAYS]
    actual = test.to_numpy(dtype=float)
    return {
        "wape": _wape(actual, predicted),
        "baseline_wape": _wape(actual, naive),
        "holdout_days": BACKTEST_DAYS,
    }


def forecast(series: pd.Series, horizon: int) -> dict:
    """Full forecast payload for the API: history, forecast, interval and accuracy."""
    if len(series) < MIN_HISTORY_DAYS:
        raise ValueError(f"At least {MIN_HISTORY_DAYS} days of history are required")
    model = fit(series)
    point, stderr = model.predict(horizon)
    lower = np.maximum(point - Z_80 * stderr, 0)
    upper = point + Z_80 * stderr
    start = model.last_date + timedelta(days=1)
    points = [
        {
            "date": (start + timedelta(days=i)).isoformat(),
            "forecast": round(float(point[i]), 2),
            "lower": round(float(lower[i]), 2),
            "upper": round(float(upper[i]), 2),
        }
        for i in range(horizon)
    ]
    recent_28 = float(series.iloc[-28:].mean())
    prior_28 = float(series.iloc[-56:-28].mean()) if len(series) >= 56 else None
    return {
        "history": [
            {"date": idx.date().isoformat(), "actual": int(val)} for idx, val in series.items()
        ],
        "forecast": points,
        "total_forecast": round(float(point.sum()), 1),
        "avg_daily_forecast": round(float(point.mean()), 2),
        "recent_avg_daily": round(recent_28, 2),
        "trend_pct": round((recent_28 - prior_28) / prior_28 * 100, 1)
        if prior_28 not in (None, 0)
        else None,
        "weekday_profile": [round(float(v), 3) for v in model.seasonal],
        "accuracy": backtest(series),
    }


def demand_profile(series: pd.Series, horizon: int = 30) -> tuple[float, float]:
    """Expected daily demand over the next `horizon` days and daily demand std-dev.

    Used by inventory health, reorder recommendations and the simulator so that
    every screen reasons from the same numbers.
    """
    if len(series) == 0 or series.sum() == 0:
        return 0.0, 0.0
    recent = series.iloc[-56:]
    std = float(recent.std(ddof=1)) if len(recent) > 1 else 0.0
    if len(series) < MIN_HISTORY_DAYS:
        return float(series.mean()), std
    point, _ = fit(series).predict(horizon)
    return float(point.mean()), std
