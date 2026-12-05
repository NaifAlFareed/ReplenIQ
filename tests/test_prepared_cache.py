import json

import numpy as np
import pandas as pd
import pytest

from src.ics487_idss import data, prepared_cache
from src.ics487_idss.run import evaluate, read_defaults


@pytest.fixture
def verified_fixture(monkeypatch, tmp_path):
    for attr, name in (("ARCHIVE", "archive.zip"), ("PROFILER", "profiler.py"), ("REFERENCE", "reference.json")):
        source = tmp_path / name
        source.write_text(name, encoding="utf-8")
        monkeypatch.setattr(data, attr, source)
    days = pd.date_range("2023-01-02", periods=35 * 7, freq="D")
    days = days[days.weekday < 5]
    daily = pd.Series(np.random.default_rng(13).integers(10, 50, size=len(days)), index=days, name="observed_units")
    week_start = pd.date_range("2023-01-02", periods=35, freq="W-MON")
    weekly = pd.DataFrame({"week_start": week_start, "week_end": week_start + pd.Timedelta(days=6),
                           "observed_units": daily.resample("W-MON", label="left", closed="left").sum().to_numpy()})
    calls = []

    def loader(archive):
        calls.append(archive)
        identity = prepared_cache._fingerprint(data.ARCHIVE, data.PROFILER, data.REFERENCE)
        audit = identity["sources"] | {"archive": str(archive), "workbook_reader": "calamine",
                                       "forecast_reference_passed": False,
                                       "checks": {"counts": {"passed": True}, "damped_holt.MAE": {"passed": False}}}
        return data.VerifiedSales(daily, weekly, daily, pd.Timestamp("2023-09-04"), audit, None)

    # Synthetic fixture uses the no-snapshot route. Real-source parity is in AppTest.
    original = prepared_cache.forecast.calibrate

    def with_fixture(daily, cutoff, _snapshots):
        return original(daily, cutoff)

    def verified(archive):
        sales = loader(archive)
        sales.development_snapshots = {}
        return sales

    monkeypatch.setattr(data, "load_verified_sales", verified)
    monkeypatch.setattr(prepared_cache.forecast, "calibrate", with_fixture)
    return calls, tmp_path / "cache"


def test_hit_reconstructs_exact_simulation(verified_fixture):
    calls, location = verified_fixture
    cold_sale, cold = prepared_cache.prepare_verified(cache_dir=location)
    warm_sale, warm = prepared_cache.prepare_verified(cache_dir=location)
    assert len(calls) == 1
    pd.testing.assert_series_equal(cold_sale.daily, warm_sale.daily)
    pd.testing.assert_frame_equal(cold_sale.weekly, warm_sale.weekly[cold_sale.weekly.columns])
    pd.testing.assert_series_equal(cold.residuals, warm.residuals)
    assert cold_sale.audit == warm_sale.audit
    a = evaluate(cold, read_defaults())
    b = evaluate(warm, read_defaults())
    assert a.bank == b.bank and a.rows == b.rows


def test_corruption_source_change_and_explicit_rebuild(verified_fixture):
    calls, location = verified_fixture
    prepared_cache.prepare_verified(cache_dir=location)
    path = next(location.glob("*.json"))
    altered = json.loads(path.read_text(encoding="utf-8"))
    altered["payload"]["calibration"]["daily_mean"] = 0
    path.write_text(json.dumps(altered), encoding="utf-8")
    _, restored = prepared_cache.prepare_verified(cache_dir=location)
    assert len(calls) == 2 and restored.daily_mean > 0
    data.REFERENCE.write_text("different source bytes", encoding="utf-8")
    prepared_cache.prepare_verified(cache_dir=location)
    assert len(calls) == 3 and len(list(location.glob("*.json"))) == 2
    prepared_cache.prepare_verified(cache_dir=location, rebuild=True)
    assert len(calls) == 4
