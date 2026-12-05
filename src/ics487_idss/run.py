"""Shared comparison workflow and local evidence export."""
import argparse
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from importlib.metadata import version
import json
from pathlib import Path
import platform
import sys
from time import perf_counter

import pandas as pd

from . import __version__
from .data import ARCHIVE, ROOT, SourceError, load_verified_sales, sha256
from .forecast import calibrate
from .inventory import Assumptions, simulate
from .scenarios import Scenario, generate
from .search import compare, family_leaders, grid, score


DEPENDENCIES = (
    "numpy", "pandas", "scipy", "statsmodels", "openpyxl", "python-calamine",
    "streamlit", "pyarrow", "pytest",
)
DEFAULTS = ROOT / "config" / "defaults.json"


def read_defaults():
    return json.loads(DEFAULTS.read_text(encoding="utf-8"))


@dataclass
class Comparison:
    settings: dict
    assumptions: Assumptions
    bank: object
    rows: tuple
    winner: object
    leaders: tuple
    elapsed: float


def evaluate(calibration, settings) -> Comparison:
    started = perf_counter()
    assumptions = Assumptions(
        settings["lead_time"], settings["ordering_cost"], settings["holding_cost"],
        settings["initial_inventory"], tuple(map(tuple, settings["initial_arrivals"])),
    )
    bank = generate(calibration, settings["seed"], settings["scenario_count"], settings["horizon_weeks"])
    rows, winner = compare(grid(calibration.daily_mean, assumptions.lead_time), bank, assumptions, settings["target"])
    return Comparison(dict(settings), assumptions, bank, rows, winner, family_leaders(rows), perf_counter() - started)


def holdout_replay(sales, frozen):
    """Replay family settings already selected using only development scenarios."""
    last_week = pd.Timestamp(sales.audit["profile"]["weekly_forecast_validation"]["holdout_end"])
    daily = sales.daily.loc[(sales.daily.index >= sales.holdout_start) &
                            (sales.daily.index < last_week + pd.Timedelta(days=7))]
    path = Scenario("observed-sales-holdout", tuple(map(int, daily)))
    return {
        "kind": "counterfactual inventory replay on observed sales proxy",
        "start": str(daily.index.min().date()),
        "end": str(daily.index.max().date()),
        "operating_days": len(daily),
        "settings_frozen_from_simulation": frozen.settings,
        "scenario_bank_sha256": frozen.bank.digest,
        "rows": [
            dict(row_record(score(leader.policy, (path,), frozen.assumptions, frozen.settings["target"])),
                 development_scenario_feasible=leader.feasible)
            for leader in frozen.leaders
        ],
    }


def row_record(row):
    metrics = asdict(row)
    metrics.pop("policy")
    metrics.pop("scenario_ids")
    metrics.pop("objective_cost")
    return {
        "policy": row.policy.label,
        "family": row.policy.family,
        "scenario_count": len(row.scenario_ids),
        **metrics,
    }


def write_json(path, value):
    path.write_text(json.dumps(value, indent=2, allow_nan=False) + "\n", encoding="utf-8")


def export(output, sales, calibration, comparison, command, source_seconds):
    output.mkdir(parents=True, exist_ok=True)
    write_json(output / "reference_check.json", sales.audit)
    sales.daily.rename("observed_units").rename_axis("date").to_csv(output / "observed_daily.csv")
    sales.weekly.to_csv(output / "observed_weekly.csv", index=False)
    pd.concat([
        calibration.weekly, calibration.residual_actuals,
        calibration.residual_predictions, calibration.residuals,
    ], axis=1).rename_axis("week_start").to_csv(
        output / "development_forecast.csv", na_rep=""
    )
    bank = comparison.bank
    write_json(output / "scenario_manifest.json", {
        "seed": comparison.settings["seed"],
        "scenario_bank_sha256": bank.digest,
        "fixed_origin": str(sales.holdout_start.date()),
        "development_start": str(calibration.weekly.index[0].date()),
        "development_end": str(calibration.weekly.index[-1].date()),
        "residual_start": str(calibration.residuals.index[0].date()),
        "residual_end": str(calibration.residuals.index[-1].date()),
        "residual_count": len(calibration.residuals),
        "residual_vintage": "history as of each week start; target as of end of that week",
        "development_mean_units_per_operating_day": calibration.daily_mean,
        "monday_zero_weekdays": bank.weekdays,
        "weekly_forecasts": bank.weekly_forecasts,
        "scenarios": [asdict(path) for path in bank.paths],
    })
    pd.DataFrame(row_record(row) for row in comparison.rows).to_csv(output / "comparison.csv", index=False)
    write_json(output / "holdout_replay.json", holdout_replay(sales, comparison))
    sample = bank.paths[0]
    for row in comparison.leaders:
        trace = simulate(sample.demand, row.policy, comparison.assumptions, trace=True).trace
        pd.DataFrame(asdict(day) for day in trace).to_csv(
            output / f"trace_{row.policy.family.replace(',', '').lower()}.csv", index=False
        )

    write_json(output / "run_manifest.json", {
        "version": __version__,
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "command": command,
        "python_executable": sys.executable,
        "python_version": platform.python_version(),
        "platform": platform.platform(),
        "dependencies": {name: version(name) for name in DEPENDENCIES},
        "input_hashes": {k: sales.audit[k] for k in (
            "zip_sha256", "workbook_sha256", "profiler_sha256", "reference_sha256"
        )} | {"defaults_sha256": sha256(DEFAULTS)},
        "assumptions": comparison.settings,
        "workbook_reader": sales.audit["workbook_reader"],
        "forecast_reference_passed": sales.audit["forecast_reference_passed"],
        "status": "FEASIBLE" if comparison.winner else "NO FEASIBLE CANDIDATE",
        "winner": row_record(comparison.winner) if comparison.winner else None,
        "scenario_bank_sha256": bank.digest,
        "candidate_count": len(comparison.rows),
        "cost_ranking": "exact decimal rates applied to integer order and unit-day totals",
        "verification_seconds": round(source_seconds, 3),
        "comparison_seconds": round(comparison.elapsed, 3),
    })


def main():
    parser = argparse.ArgumentParser(description="Verify source, compare inventory policies and export evidence.")
    parser.add_argument("--archive", type=Path, default=ARCHIVE)
    parser.add_argument("--output", type=Path, default=ROOT / "results")
    parser.add_argument("--original-reader", action="store_true", help="Run with the original openpyxl workbook reader.")
    args = parser.parse_args()
    started = perf_counter()
    try:
        sales = load_verified_sales(args.archive, original_reader=args.original_reader)
        source_seconds = perf_counter() - started
        calibration = calibrate(sales.development_daily, sales.holdout_start, sales.development_snapshots)
        comparison = evaluate(calibration, read_defaults())
        export(args.output, sales, calibration, comparison,
               [sys.executable, "-m", "src.ics487_idss.run", *sys.argv[1:]], source_seconds)
    except (SourceError, OSError, ValueError) as exc:
        parser.exit(1, f"IDSS error: {exc}\n")

    count = sales.audit["profile"]["series_stats"]["total_units"]
    print(f"Source and cleaning counts verified: {count:,.0f} units in {source_seconds:.2f}s.")
    if sales.audit["forecast_reference_passed"]:
        print("Both forecast models pass the reference tolerances.")
    else:
        print("Holt benchmark exceeds the October reference tolerances. See reference_check.json.")
    print(f"Evaluated {len(comparison.rows)} candidates in {comparison.elapsed:.2f}s.")
    if comparison.winner:
        row = comparison.winner
        print(f"{row.policy.label}: fill {row.aggregate_fill:.4%}, expected cost {row.expected_cost:.2f} cost units/path.")
    else:
        print("NO FEASIBLE CANDIDATE")
    print(f"Evidence: {args.output}")


if __name__ == "__main__":
    main()
