import json
from zipfile import ZipFile

import pandas as pd
import pytest

from src.ics487_idss.data import (
    ARCHIVE, REFERENCE, WORKBOOK, ZIP_HASH, SourceError,
    development_sales, extract_verified, load_profiler, verify_reference,
)


def test_workbook_identity_and_wrong_hash(tmp_path):
    assert extract_verified(ARCHIVE, tmp_path) == ZIP_HASH
    fake = tmp_path / "fake.zip"
    with ZipFile(fake, "w") as archive:
        archive.writestr(WORKBOOK, "wrong workbook")
    with pytest.raises(SourceError, match="Workbook SHA-256 mismatch"):
        extract_verified(fake, tmp_path)


def test_missing_and_corrupt_archives(tmp_path):
    file = tmp_path / "data.zip"
    with pytest.raises(SourceError, match="missing"):
        extract_verified(file, tmp_path)
    file.write_bytes(b"bad")
    with pytest.raises(SourceError, match="corrupt"):
        extract_verified(file, tmp_path)


def test_original_cleaning_and_development_as_of_cutoff():
    profiler, _ = load_profiler()
    raw = pd.DataFrame([
        ("100", " 85123a ", "holder", 4, "2011-01-03 09:00", 2, "1", "UK"),
        ("100", " 85123a ", "holder", 4, "2011-01-03 09:00", 2, "1", "UK"),
        ("200", "OTHER", "other", 8, "2011-01-04", 2, "1", "UK"),
        ("101", "85123A", "holder", 3, "2011-01-05", 2, "1", "UK"),
        ("C102", "85123A", "holder", -3, "2011-01-06", 2, "1", "UK"),
        ("C103", "85123A", "holder", -7, "2011-01-07", 2, "1", "UK"),
        ("C104", "85123A", "wrong name", -4, "2011-01-18", 2, "1", "UK"),
        ("300", "OTHER", "holder", 6, "2011-01-23", 2, "1", "UK"),
    ], columns=["Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country"])
    raw["InvoiceDate"] = pd.to_datetime(raw["InvoiceDate"], format="mixed")
    base, dates, audit = profiler["preprocess_base"](raw)
    target, cancellations = profiler["cancellation_aware_target"](base)
    daily, weekly, eligible = profiler["build_daily_weekly"](target, dates)
    assert audit["duplicate_rows_removed"] == 1
    assert cancellations["matched_full_reversals"] == 2
    assert cancellations["unmatched_cancel_or_return_rows"] == 1
    assert daily.tolist() == [0, 0, 0, 0]
    assert weekly["business_active_days"].tolist() == [3, 0, 1]
    assert eligible["week_start"].tolist() == [pd.Timestamp("2011-01-03"), pd.Timestamp("2011-01-17")]
    dev = development_sales(base, dates, pd.Timestamp("2011-01-10"), profiler["cancellation_aware_target"])
    assert dev.tolist() == [4, 0, 0]


def test_reference_tolerance():
    raw = REFERENCE.read_bytes()
    reference = json.loads(raw)
    actual = json.loads(raw)
    assert all(check["passed"] for check in verify_reference(actual, reference).values())
    actual["series_stats"]["total_units"] += 1
    actual["weekly_forecast_validation"]["damped_holt"]["WAPE_pct"] += .051
    checks = verify_reference(actual, reference)
    assert not checks["series_stats.total_units"]["passed"]
    assert not checks["damped_holt.WAPE_pct"]["passed"]
