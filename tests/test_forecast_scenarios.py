import numpy as np
import pandas as pd

from src.ics487_idss.data import development_sales, development_weekly_snapshots, load_profiler
from src.ics487_idss import forecast
from src.ics487_idss.forecast import MIN_HISTORY, calibrate
from src.ics487_idss.scenarios import allocate, generate


def test_chronology_signed_errors_and_seeded_exact_week_totals():
    dates = pd.date_range("2010-01-04", periods=42 * 7)
    dates = dates[dates.weekday < 5]
    demand = pd.Series(np.random.default_rng(1).integers(0, 250, len(dates)), index=dates)
    cutoff = pd.Timestamp("2010-09-13")
    trained = calibrate(demand, cutoff)
    mutated = demand.copy()
    mutated.loc[mutated.index >= cutoff] *= 100
    separate = calibrate(mutated, cutoff)
    pd.testing.assert_series_equal(trained.weekly, separate.weekly)
    pd.testing.assert_series_equal(trained.residuals, separate.residuals)
    assert len(trained.residuals) == len(trained.weekly) - MIN_HISTORY
    assert trained.residuals.index.max() < cutoff
    assert trained.residuals.min() < 0 < trained.residuals.max()
    bank = generate(trained, 487, 10, 8)
    assert bank == generate(separate, 487, 10, 8)
    assert bank.digest != generate(trained, 488, 10, 8).digest
    assert bank.weekdays == (0, 1, 2, 3, 4)
    for path in bank.paths:
        assert all(type(unit) is int and unit >= 0 for unit in path.demand)
        assert tuple(sum(path.demand[i:i + 5]) for i in range(0, len(path.demand), 5)) == path.weekly_totals


def test_allocation_tie_and_zero():
    assert allocate(2, (1 / 3, 1 / 3, 1 / 3)) == (1, 1, 0)
    assert allocate(7, (0.1, 0.4, 0.5)) == (1, 3, 3)
    assert allocate(0, (0.1, 0.9)) == (0, 0)


def test_rolling_residuals_use_cancellation_information_available_at_each_origin(monkeypatch):
    weeks = pd.date_range("2010-01-04", periods=30, freq="W-MON")
    quantities = [10] + [3] * 25 + [8, 3, 3]
    transactions = [
        (week, qty, str(i), False) for i, (week, qty) in enumerate(zip(weeks, quantities))
    ]
    return_date = weeks[27] + pd.Timedelta(days=1)
    transactions.extend([(return_date, -10, "0", True), (return_date, -8, "26", True)])
    base = pd.DataFrame(transactions, columns=[
        "InvoiceDate", "Quantity", "Customer ID_norm", "is_cancel_invoice",
    ]).assign(StockCode_norm="85123A", Price=1.0)
    profiler, _ = load_profiler()
    pair = profiler["cancellation_aware_target"]
    cutoff = weeks[-1]
    fixed_origin = development_sales(base, weeks[:-1], cutoff, pair)
    snapshots = development_weekly_snapshots(base, weeks[:-1], weeks[26:-1], pair)

    histories = []

    class SumPredictor:
        def __init__(self, values):
            histories.append(values.copy())
            self.total = sum(values)

        def forecast(self, steps):
            return [self.total] * steps

    monkeypatch.setattr(forecast, "fit_holt", SumPredictor)
    result = calibrate(fixed_origin, cutoff, snapshots)
    assert [history[0] for history in histories] == [10, 10, 0, 0]
    assert result.residual_actuals.tolist() == [8, 3, 3]
    assert result.residual_predictions.tolist() == [85, 93, 78]
    assert result.residuals.tolist() == [-77, -90, -75]
    assert result.weekly.loc[weeks[26]] == 0
