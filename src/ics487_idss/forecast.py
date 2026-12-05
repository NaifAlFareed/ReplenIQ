"""Development-only calibration and a frozen Holt forecast origin."""
from dataclasses import dataclass

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import Holt

MIN_HISTORY = 26


@dataclass
class Calibration:
    weekly: pd.Series
    residuals: pd.Series
    weekday_patterns: tuple[tuple[int, ...], ...]
    share_patterns: tuple[tuple[float, ...], ...]
    daily_mean: float
    fit: object
    residual_actuals: pd.Series
    residual_predictions: pd.Series


def fit_holt(y):
    """Use the same estimated initialization and fit options as the profiler."""
    return Holt(y, damped_trend=True, initialization_method="estimated").fit(
        optimized=True, remove_bias=False
    )


def calibrate(daily: pd.Series, cutoff: pd.Timestamp, snapshots=None) -> Calibration:
    """Fit on complete development trading weeks, excluding the first partial week."""
    before = daily.loc[daily.index < cutoff].sort_index()
    monday = before.index - pd.to_timedelta(before.index.weekday, unit="D")
    complete = (monday >= before.index.min()) & (monday + pd.Timedelta(days=7) <= cutoff)
    groups = list(before.loc[complete].groupby(monday[complete]))
    if len(groups) <= MIN_HISTORY:
        raise ValueError("Development history needs more than 26 complete trading weeks.")

    weekly = pd.Series({date: int(week.sum()) for date, week in groups}, name="observed_units")
    y = weekly.to_numpy(dtype=float)
    residual_weeks = weekly.index[MIN_HISTORY:]
    actuals = []
    predictions = []
    for index, week in enumerate(residual_weeks, MIN_HISTORY):
        history = y[:index]
        actual = y[index]
        if snapshots is not None:
            history = snapshots[week].loc[weekly.index[:index]].to_numpy(dtype=float)
            actual = snapshots[week + pd.Timedelta(days=7)].loc[week]
        actuals.append(actual)
        predictions.append(max(0.0, float(fit_holt(history).forecast(1)[0])))
    actuals = pd.Series(actuals, index=residual_weeks, name="target_units_as_of_week_end")
    predictions = pd.Series(predictions, index=residual_weeks, name="forecast_as_of_week_start")
    residuals = (actuals - predictions).rename("signed_residual")
    patterns = []
    shares = []
    for _, week in groups:
        patterns.append(tuple(int(day) for day in week.index.weekday))
        total = int(week.sum())
        shares.append(tuple(week / total) if total else (1 / len(week),) * len(week))
    return Calibration(
        weekly, residuals, tuple(patterns), tuple(shares),
        float(before.loc[complete].mean()), fit_holt(y), actuals, predictions,
    )
