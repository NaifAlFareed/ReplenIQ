#!/usr/bin/env python3
"""
ICS487 Team 7 — UCI Online Retail II / StockCode 85123A
Corrected reproducibility profiler (verification version)

Key corrections versus the previous profiler:
1) exact duplicates are removed BEFORE any downstream counting/cleaning;
2) cancellation rows are paired only to earlier unmatched positive rows using
   normalized SKU + customer + abs(quantity) + price, with deterministic
   most-recent-prior matching;
3) matched original positives are removed from the demand proxy;
4) unmatched cancellations/returns remain diagnostics and are never converted
   into positive demand;
5) weekly indexing is a complete Monday-Sunday calendar grid;
6) incomplete first/last calendar weeks are dropped from forecast evaluation;
7) full-closure weeks are retained and explicitly flagged rather than silently
   interpreted as ordinary zero-demand weeks;
8) forecast evaluation is chronological and uses only complete, model-eligible
   weekly observations.

Authoritative source:
https://archive.ics.uci.edu/dataset/502/online+retail+ii
Expected workbook SHA-256:
bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980

Usage:
    python ICS487_Team7_UCI_85123A_Profile_v2.py online_retail_II.xlsx

Dependencies:
    pandas, openpyxl, statsmodels, numpy
"""

from __future__ import annotations

import hashlib
import json
import math
import sys
from collections import defaultdict, deque
from pathlib import Path

import numpy as np
import pandas as pd
from statsmodels.tsa.holtwinters import ExponentialSmoothing, Holt

TARGET = "85123A"
EXPECTED_SHA256 = "bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980"
SHEETS = ["Year 2009-2010", "Year 2010-2011"]


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def norm_code(x) -> str:
    return str(x).strip().upper()


def norm_invoice(x) -> str:
    # Excel may coerce numeric invoices to floats; remove a terminal ".0".
    s = str(x).strip()
    return s[:-2] if s.endswith(".0") else s


def read_official_workbook(path: Path) -> pd.DataFrame:
    digest = sha256(path)
    if digest != EXPECTED_SHA256:
        raise SystemExit(
            f"SHA-256 mismatch.\nExpected: {EXPECTED_SHA256}\nObserved: {digest}\n"
            "Refusing to continue because this verification run requires the "
            "official UCI workbook or a byte-identical copy."
        )

    frames = []
    for sheet in SHEETS:
        x = pd.read_excel(
            path,
            sheet_name=sheet,
            dtype={"Invoice": str, "StockCode": str, "Customer ID": str},
            engine="openpyxl",
        )
        x["_source_sheet"] = sheet
        frames.append(x)

    df = pd.concat(frames, ignore_index=True)
    if len(df) != 1_067_371:
        raise SystemExit(f"Unexpected raw row count: {len(df):,}")
    return df


def preprocess_base(df: pd.DataFrame):
    raw_rows = len(df)

    # CORRECTION 1: remove exact duplicates before any later processing.
    dup_mask = df.duplicated(keep="first")
    duplicate_rows = int(dup_mask.sum())
    x = df.loc[~dup_mask].copy()

    x["Invoice"] = x["Invoice"].map(norm_invoice)
    x["StockCode_norm"] = x["StockCode"].map(norm_code)
    x["InvoiceDate"] = pd.to_datetime(x["InvoiceDate"], errors="coerce")
    x["Quantity"] = pd.to_numeric(x["Quantity"], errors="coerce")
    x["Price"] = pd.to_numeric(x["Price"], errors="coerce")
    x["Customer ID_norm"] = x["Customer ID"].fillna("").astype(str).str.strip()
    x["Description_norm"] = x["Description"].fillna("").astype(str).str.strip()
    x["Country_norm"] = x["Country"].fillna("").astype(str).str.strip()

    x["is_cancel_invoice"] = x["Invoice"].str.upper().str.startswith("C", na=False)
    x["is_negative_qty"] = x["Quantity"].fillna(0) < 0
    x["is_nonpositive_qty"] = x["Quantity"].fillna(0) <= 0
    x["is_nonpositive_price"] = x["Price"].fillna(0) <= 0

    # "Business-active day" means the dataset records at least one ordinary
    # positive-price positive-quantity non-cancelled transaction somewhere.
    valid_business = (
        x["InvoiceDate"].notna()
        & ~x["is_cancel_invoice"]
        & (x["Quantity"] > 0)
        & (x["Price"] > 0)
    )
    business_days = pd.DatetimeIndex(
        sorted(x.loc[valid_business, "InvoiceDate"].dt.normalize().unique())
    )

    audit = {
        "raw_rows": raw_rows,
        "duplicate_rows_removed": duplicate_rows,
        "rows_after_duplicate_removal": len(x),
        "business_active_days": len(business_days),
    }
    return x, business_days, audit


def cancellation_aware_target(x: pd.DataFrame):
    t = x.loc[x["StockCode_norm"] == TARGET].copy()
    t = t.sort_values(["InvoiceDate"], kind="mergesort").reset_index()

    # Positive candidate = ordinary sale line that could enter demand proxy.
    t["is_positive_candidate"] = (
        t["InvoiceDate"].notna()
        & ~t["is_cancel_invoice"]
        & (t["Quantity"] > 0)
        & (t["Price"] > 0)
    )

    # Cancellation/return candidate.
    t["is_cancel_candidate"] = (
        t["InvoiceDate"].notna()
        & ((t["is_cancel_invoice"]) | (t["Quantity"] < 0))
        & (t["Quantity"] < 0)
        & (t["Price"] > 0)
    )

    # CORRECTION 2: deterministic pairing.
    # Use normalized SKU + customer + absolute quantity + price.
    # Match only an EARLIER, currently unmatched positive row.
    # Most-recent-prior matching minimizes ambiguity for repeated identical orders.
    stacks = defaultdict(deque)
    paired_positive_rowids = set()
    paired_cancel_rowids = set()

    for ridx, row in t.iterrows():
        cust = row["Customer ID_norm"]
        price = row["Price"]
        qty = row["Quantity"]

        if pd.isna(price) or pd.isna(qty):
            continue

        key = (
            row["StockCode_norm"],
            cust,
            int(abs(qty)),
            round(float(price), 6),
        )

        if row["is_positive_candidate"]:
            stacks[key].append(ridx)
        elif row["is_cancel_candidate"]:
            # Most recent unmatched earlier positive.
            if stacks[key]:
                pos_ridx = stacks[key].pop()
                # Chronology is guaranteed by sorted iteration.
                paired_positive_rowids.add(pos_ridx)
                paired_cancel_rowids.add(ridx)

    t["paired_positive_removed"] = t.index.isin(paired_positive_rowids)
    t["paired_cancellation"] = t.index.isin(paired_cancel_rowids)

    # Demand-proxy line = valid positive transaction that is NOT later paired
    # to a cancellation/return.
    t["keep_demand_proxy"] = t["is_positive_candidate"] & ~t["paired_positive_removed"]

    unresolved_cancel = t["is_cancel_candidate"] & ~t["paired_cancellation"]

    audit = {
        "target_raw_lines_after_dedup": len(t),
        "target_positive_candidates": int(t["is_positive_candidate"].sum()),
        "target_cancel_candidates": int(t["is_cancel_candidate"].sum()),
        "matched_full_reversals": len(paired_cancel_rowids),
        "positive_originals_removed_by_pairing": len(paired_positive_rowids),
        "unmatched_cancel_or_return_rows": int(unresolved_cancel.sum()),
        "kept_demand_proxy_lines": int(t["keep_demand_proxy"].sum()),
    }
    return t, audit


def build_daily_weekly(t: pd.DataFrame, business_days: pd.DatetimeIndex):
    kept = t.loc[t["keep_demand_proxy"]].copy()
    kept["date"] = kept["InvoiceDate"].dt.normalize()

    daily = kept.groupby("date")["Quantity"].sum().sort_index()
    daily_on_business_days = daily.reindex(business_days, fill_value=0.0)

    first_date = business_days.min()
    last_date = business_days.max()

    # Complete Monday-Sunday weekly calendar.
    first_monday = first_date - pd.Timedelta(days=first_date.weekday())
    last_monday = last_date - pd.Timedelta(days=last_date.weekday())
    week_starts = pd.date_range(first_monday, last_monday, freq="W-MON")

    w = pd.DataFrame({"week_start": week_starts})
    w["week_end"] = w["week_start"] + pd.Timedelta(days=6)

    # Drop incomplete boundary weeks for all forecast metrics.
    w["complete_boundary_week"] = (
        (w["week_start"] >= first_date)
        & (w["week_end"] <= last_date)
    )

    # Aggregate target demand proxy.
    daily_df = daily.rename("units").reset_index().rename(columns={"date": "day"})
    if not daily_df.empty:
        daily_df["week_start"] = (
            daily_df["day"] - pd.to_timedelta(daily_df["day"].dt.weekday, unit="D")
        )
        weekly_units = daily_df.groupby("week_start")["units"].sum()
    else:
        weekly_units = pd.Series(dtype=float)

    w["units"] = w["week_start"].map(weekly_units).fillna(0.0)

    # Count business-active days in each calendar week.
    b = pd.DataFrame({"day": business_days})
    b["week_start"] = b["day"] - pd.to_timedelta(b["day"].dt.weekday, unit="D")
    active_days = b.groupby("week_start").size()
    w["business_active_days"] = w["week_start"].map(active_days).fillna(0).astype(int)

    # Full closure/non-observation week is retained in weekly panel and flagged.
    w["is_trading_week"] = w["business_active_days"] > 0

    model_weeks = w.loc[
        w["complete_boundary_week"] & w["is_trading_week"]
    ].copy()

    return daily_on_business_days, w, model_weeks


def metrics(actual, pred, mase_scale):
    actual = np.asarray(actual, dtype=float)
    pred = np.asarray(pred, dtype=float)
    err = actual - pred
    ae = np.abs(err)
    denom = np.abs(actual).sum()
    sm_denom = np.abs(actual) + np.abs(pred)

    return {
        "MAE": float(ae.mean()),
        "RMSE": float(np.sqrt(np.mean(err ** 2))),
        "WAPE_pct": float(100 * ae.sum() / denom) if denom else math.nan,
        "sMAPE_pct": float(
            np.mean(np.where(sm_denom == 0, 0, 200 * ae / sm_denom))
        ),
        "MASE": float(ae.mean() / mase_scale) if mase_scale > 0 else math.nan,
    }


def fit_damped_holt(train: np.ndarray):
    # Lightweight ETS-family model, with deterministic configuration.
    model = Holt(
        train,
        damped_trend=True,
        initialization_method="estimated",
    )
    return model.fit(optimized=True, remove_bias=False)


def chronological_weekly_validation(model_weeks: pd.DataFrame):
    y = model_weeks["units"].astype(float).to_numpy()
    dates = model_weeks["week_start"].tolist()

    if len(y) < 70:
        raise RuntimeError("Too few complete trading weeks for requested validation.")

    # Reserve the last 38 eligible weeks when possible, while leaving enough
    # training history. This is expanding-window one-step-ahead validation.
    holdout_n = min(38, max(12, len(y) // 3))
    start = len(y) - holdout_n

    train0 = y[:start]
    mase_scale = float(np.mean(np.abs(np.diff(train0))))

    actual, ets_pred, sn_pred, sn_used_dates = [], [], [], []

    # Seasonal naive is same ISO week in prior calendar year when present.
    value_by_iso = {}
    for i, d in enumerate(dates):
        iso = pd.Timestamp(d).isocalendar()
        value_by_iso[(int(iso.year), int(iso.week))] = y[i]

    for i in range(start, len(y)):
        hist = y[:i]
        fit = fit_damped_holt(hist)
        ets = float(fit.forecast(1)[0])

        d = pd.Timestamp(dates[i])
        iso = d.isocalendar()
        prev_key = (int(iso.year) - 1, int(iso.week))
        if prev_key not in value_by_iso:
            # For fair baseline comparison, evaluate only weeks having a
            # same-week-prior-year seasonal-naive benchmark.
            continue

        actual.append(y[i])
        ets_pred.append(max(0.0, ets))
        sn_pred.append(float(value_by_iso[prev_key]))
        sn_used_dates.append(d)

    if not actual:
        raise RuntimeError("No holdout weeks have a valid prior-year seasonal-naive match.")

    return {
        "n_holdout_weeks_compared": len(actual),
        "holdout_start": str(min(sn_used_dates).date()),
        "holdout_end": str(max(sn_used_dates).date()),
        "seasonal_naive": metrics(actual, sn_pred, mase_scale),
        "damped_holt": metrics(actual, ets_pred, mase_scale),
    }


def summarize_series(daily, weekly_panel, model_weeks):
    vals = daily.to_numpy(dtype=float)
    return {
        "business_day_observations": int(len(vals)),
        "positive_business_days": int((vals > 0).sum()),
        "zero_sale_business_days": int((vals == 0).sum()),
        "total_units": float(vals.sum()),
        "daily_mean": float(vals.mean()),
        "daily_median": float(np.median(vals)),
        "daily_sd": float(vals.std(ddof=1)),
        "daily_cv": float(vals.std(ddof=1) / vals.mean()),
        "daily_p90": float(np.quantile(vals, 0.90)),
        "daily_p95": float(np.quantile(vals, 0.95)),
        "daily_p99": float(np.quantile(vals, 0.99)),
        "daily_max": float(vals.max()),
        "calendar_week_rows_after_grid": int(len(weekly_panel)),
        "complete_boundary_weeks": int(weekly_panel["complete_boundary_week"].sum()),
        "full_closure_weeks": int(
            (
                weekly_panel["complete_boundary_week"]
                & ~weekly_panel["is_trading_week"]
            ).sum()
        ),
        "model_eligible_complete_trading_weeks": int(len(model_weeks)),
    }


def main(workbook_path: str):
    path = Path(workbook_path)
    df = read_official_workbook(path)

    base, business_days, base_audit = preprocess_base(df)
    target, cancel_audit = cancellation_aware_target(base)
    daily, weekly_panel, model_weeks = build_daily_weekly(target, business_days)
    stats = summarize_series(daily, weekly_panel, model_weeks)
    forecast = chronological_weekly_validation(model_weeks)

    # Diagnostics requested by Control Room.
    kept = target.loc[target["keep_demand_proxy"]].copy()
    price_profile = (
        kept["Price"].dropna().value_counts().sort_index().to_dict()
    )
    descriptions = target["Description_norm"].value_counts().head(20).to_dict()
    countries = (
        kept.groupby("Country_norm")["Quantity"].sum().sort_values(ascending=False).to_dict()
    )
    customers = (
        kept.loc[kept["Customer ID_norm"] != ""]
        .groupby("Customer ID_norm")["Quantity"]
        .sum()
        .sort_values(ascending=False)
        .head(20)
        .to_dict()
    )

    out = {
        "source": {
            "path": str(path),
            "sha256": sha256(path),
            "expected_sha256": EXPECTED_SHA256,
        },
        "base_audit": base_audit,
        "cancellation_audit": cancel_audit,
        "series_stats": stats,
        "weekly_forecast_validation": forecast,
        "price_profile_counts": {str(k): int(v) for k, v in price_profile.items()},
        "top_descriptions": {str(k): int(v) for k, v in descriptions.items()},
        "country_positive_units": {str(k): float(v) for k, v in countries.items()},
        "top_customer_positive_units": {str(k): float(v) for k, v in customers.items()},
    }

    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    if len(sys.argv) != 2:
        raise SystemExit(
            "Usage: python ICS487_Team7_UCI_85123A_Profile_v2.py online_retail_II.xlsx"
        )
    main(sys.argv[1])
