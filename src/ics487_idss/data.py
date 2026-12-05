"""Verify and reuse the read-only Team 7 UCI profiler."""
from dataclasses import dataclass
import hashlib
import io
import json
import math
from pathlib import Path
import shutil
from tempfile import TemporaryDirectory
from zipfile import BadZipFile, ZipFile

import pandas as pd

from .forecast import MIN_HISTORY

ROOT = Path(__file__).resolve().parents[2]
PROPOSAL = ROOT.parent / "01. Proposal"
ARCHIVE = PROPOSAL / "online+retail+ii.zip"
PROFILER = PROPOSAL / "ICS487_Team7_UCI_85123A_Profile_v2_execution_fix.py"
REFERENCE = PROPOSAL / "ICS487_Team7_UCI_85123A_Verified_Run_2026-10-20.json"
ZIP_HASH = "572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb"
WORKBOOK_HASH = "bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980"
PROFILER_HASH = "4b8faa7b8a4253b705a6259154fd6480d8b7eac0106a73d23c1493d632aa9d09"
WORKBOOK = "online_retail_II.xlsx"
AUDIT_SECTIONS = ("base_audit", "cancellation_audit", "series_stats")
FORECAST_SECTION = "weekly_forecast_validation"


class SourceError(ValueError):
    """A source file is missing, unreadable or different from the expected baseline."""


@dataclass
class VerifiedSales:
    daily: pd.Series
    weekly: pd.DataFrame
    development_daily: pd.Series
    holdout_start: pd.Timestamp
    audit: dict
    development_snapshots: dict[pd.Timestamp, pd.Series]


def sha256(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def extract_verified(archive: Path, destination: Path) -> str:
    """Extract only the expected member into an isolated temporary directory."""
    workbook = destination / WORKBOOK
    try:
        with ZipFile(archive) as zipped, zipped.open(WORKBOOK) as source:
            with workbook.open("wb") as output:
                shutil.copyfileobj(source, output)
    except FileNotFoundError as exc:
        raise SourceError(f"Dataset ZIP missing: {archive}") from exc
    except (BadZipFile, KeyError, RuntimeError) as exc:
        raise SourceError(f"Dataset ZIP is corrupt or lacks {WORKBOOK}: {archive}") from exc

    digest = sha256(workbook)
    if digest != WORKBOOK_HASH:
        raise SourceError(f"Workbook SHA-256 mismatch. Expected {WORKBOOK_HASH}, got {digest}.")
    return sha256(archive)


def load_profiler(path: Path = PROFILER) -> tuple[dict, str]:
    source = path.read_bytes()
    digest = hashlib.sha256(source).hexdigest()
    if digest != PROFILER_HASH:
        raise SourceError(f"Verified profiler SHA-256 mismatch: {digest}.")
    namespace = {"__name__": "team7_verified_profiler", "__file__": str(path)}
    exec(compile(source, str(path), "exec"), namespace)
    return namespace, digest


def verify_reference(observed: dict, reference: dict) -> dict:
    """Check exact profile counts, cutoff dates and forecast MAE/WAPE tolerances."""
    checks = {}
    for section in AUDIT_SECTIONS:
        for key, expected in reference[section].items():
            actual = observed[section][key]
            tolerance = 0 if isinstance(expected, int) or key == "total_units" else 1e-7
            checks[f"{section}.{key}"] = (actual, expected, tolerance)

    expected_forecast = reference[FORECAST_SECTION]
    forecast = observed[FORECAST_SECTION]
    for key in ("holdout_start", "holdout_end", "n_holdout_weeks_compared"):
        checks[key] = (forecast[key], expected_forecast[key], 0)
    for model in ("damped_holt", "seasonal_naive"):
        for metric in ("MAE", "WAPE_pct"):
            checks[f"{model}.{metric}"] = (forecast[model][metric], expected_forecast[model][metric], 0.05)

    report = {}
    for key, (actual, expected, tolerance) in checks.items():
        passed = (
            math.isclose(actual, expected, rel_tol=0, abs_tol=tolerance)
            if tolerance else actual == expected
        )
        report[key] = {"actual": actual, "reference": expected, "tolerance": tolerance, "passed": passed}
    return report


def read_workbook_fast(path: Path, sheets) -> pd.DataFrame:
    """Read the already hash-verified workbook using the same sheets and dtypes."""
    frames = pd.read_excel(
        path, sheet_name=sheets, engine="calamine",
        dtype={"Invoice": str, "StockCode": str, "Customer ID": str},
    )
    return pd.concat(
        [frame.assign(_source_sheet=sheet) for sheet, frame in frames.items()],
        ignore_index=True,
    )


def load_verified_sales(archive: Path = ARCHIVE, *, original_reader=False) -> VerifiedSales:
    """Run the preserved profiler once and capture its stdout privately.

    Hooks retain only the aggregate panels and recompute development sales
    as of the holdout cutoff, so later returns cannot change calibration.
    """
    try:
        with TemporaryDirectory(prefix="ics487-") as temporary:
            temp = Path(temporary)
            zip_digest = extract_verified(archive, temp)
            profiler, profiler_digest = load_profiler()
            reference_bytes = REFERENCE.read_bytes()
            reference = json.loads(reference_bytes)
            captured = {}

            def capture_panels(target, business_days):
                daily, weekly, eligible = build_panels(target, business_days)
                captured.update(daily=daily, weekly=weekly)
                return daily, weekly, eligible

            def capture_base(raw):
                base, dates, audit = preprocess(raw)
                captured.update(base=base, dates=dates)
                return base, dates, audit

            build_panels = profiler["build_daily_weekly"]
            preprocess = profiler["preprocess_base"]
            profiler["build_daily_weekly"] = capture_panels
            profiler["preprocess_base"] = capture_base
            if not original_reader:
                profiler["read_official_workbook"] = lambda path: read_workbook_fast(path, profiler["SHEETS"])
            with io.StringIO() as stdout:
                # Scope stdout capture to this profiler namespace in Streamlit.
                profiler["print"] = lambda payload: print(payload, file=stdout)
                profiler["main"](str(temp / WORKBOOK))
                raw_profile = json.loads(stdout.getvalue())

            # Release transaction-level data before returning. Persist aggregates only.
            profile = {key: raw_profile[key] for key in (*AUDIT_SECTIONS, FORECAST_SECTION)}
            checks = verify_reference(profile, reference)
            failures = [name for name, check in checks.items() if not check["passed"]]
            data_failures = [name for name in failures if not name.startswith("damped_holt.")]
            if data_failures:
                details = {name: checks[name] for name in data_failures}
                raise SourceError(f"Reference baseline mismatch: {details}")

            cutoff = pd.Timestamp(profile[FORECAST_SECTION]["holdout_start"])
            base = captured.pop("base")
            dates = captured.pop("dates")
            dev_daily = development_sales(base, dates, cutoff, profiler["cancellation_aware_target"])
            weekly = captured["weekly"]
            development_weeks = weekly.loc[
                weekly["complete_boundary_week"] & weekly["is_trading_week"] & (weekly["week_end"] < cutoff),
                "week_start",
            ].iloc[MIN_HISTORY:]
            snapshots = development_weekly_snapshots(
                base, dates, development_weeks, profiler["cancellation_aware_target"]
            )
    except (OSError, SystemExit) as exc:
        raise SourceError(f"Unable to verify the UCI sources: {exc}") from exc

    audit = {
        "archive": str(archive),
        "zip_sha256": zip_digest,
        "zip_matches_canonical": zip_digest == ZIP_HASH,
        "workbook_sha256": WORKBOOK_HASH,
        "profiler_sha256": profiler_digest,
        "reference_sha256": hashlib.sha256(reference_bytes).hexdigest(),
        "workbook_reader": "openpyxl" if original_reader else "calamine",
        "forecast_reference_passed": not failures,
        "checks": checks,
        "profile": profile,
    }
    return VerifiedSales(captured["daily"], captured["weekly"], dev_daily, cutoff, audit, snapshots)


def development_sales(base, dates, cutoff, pair_cancellations) -> pd.Series:
    """Aggregate positives using only cancellation events before cutoff."""
    target_base = base.loc[(base["InvoiceDate"] < cutoff) & (base["StockCode_norm"] == "85123A")]
    target, _ = pair_cancellations(target_base)
    kept = target.loc[target["keep_demand_proxy"]]
    totals = kept.groupby(kept["InvoiceDate"].dt.normalize())["Quantity"].sum()
    return totals.reindex(dates[dates < cutoff], fill_value=0).astype(int)


def development_weekly_snapshots(base, dates, residual_weeks, pair_cancellations):
    """Capture aggregate units at each forecast origin and target week-end."""
    origins = set(residual_weeks)
    boundaries = origins | {week + pd.Timedelta(days=7) for week in origins}
    target_base = base.loc[base["StockCode_norm"] == "85123A"]
    return {
        boundary: development_sales(target_base, dates, boundary, pair_cancellations)
        .resample("W-MON", closed="left", label="left").sum()
        for boundary in sorted(boundaries)
    }
