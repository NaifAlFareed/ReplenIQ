"""Measure the original preparation path or the verified persistent cache."""
import argparse
from collections import defaultdict
from functools import wraps
import json
from pathlib import Path
import sys
from time import perf_counter, process_time

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.ics487_idss import data, forecast, run


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("output", type=Path)
    parser.add_argument("--cache-dir", type=Path)
    args = parser.parse_args()
    times = defaultdict(float)
    counts = defaultdict(int)
    in_snapshot = False

    def timed(name, func):
        @wraps(func)
        def wrapped(*args, **kwargs):
            start = perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                stage = "as_of_snapshot_pairing" if name == "cleaning" and in_snapshot else name
                times[stage] += perf_counter() - start
                counts[stage] += 1
        return wrapped

    original_profiler = data.load_profiler

    def load_profiler(*args, **kwargs):
        profiler, digest = timed("source_verification", original_profiler)(*args, **kwargs)
        for name in ("preprocess_base", "cancellation_aware_target", "build_daily_weekly", "summarize_series"):
            profiler[name] = timed("cleaning", profiler[name])
        name = "chronological_weekly_validation"
        profiler[name] = timed("retrospective_forecasting", profiler[name])
        return profiler, digest

    original_snapshots = data.development_weekly_snapshots

    def snapshots(*args, **kwargs):
        nonlocal in_snapshot
        in_snapshot = True
        try:
            return timed("as_of_snapshots", original_snapshots)(*args, **kwargs)
        finally:
            in_snapshot = False

    data.load_profiler = load_profiler
    data.development_weekly_snapshots = snapshots
    for attr, stage in (("extract_verified", "source_verification"),
                        ("verify_reference", "source_verification"),
                        ("read_workbook_fast", "workbook_loading")):
        setattr(data, attr, timed(stage, getattr(data, attr)))
    forecast.calibrate = timed("residual_calibration", forecast.calibrate)
    start, cpu = perf_counter(), process_time()
    if args.cache_dir:
        from src.ics487_idss import prepared_cache
        prepared_cache._fingerprint = timed("cache_source_identity", prepared_cache._fingerprint)
        prepared_cache._restore = timed("cache_restore_and_final_fit", prepared_cache._restore)
        sales, calibration = prepared_cache.prepare_verified(cache_dir=args.cache_dir)
    else:
        sales = data.load_verified_sales()
        calibration = forecast.calibrate(sales.development_daily, sales.holdout_start, sales.development_snapshots)
    prepared = perf_counter() - start
    default = timed("default_simulation", run.evaluate)(calibration, run.read_defaults())
    timed("what_if_simulation", run.evaluate)(calibration, run.read_defaults() | {"lead_time": 5})
    output = {
        "prepare_seconds": prepared,
        "total_seconds": perf_counter() - start,
        "cpu_seconds": process_time() - cpu,
        "stages_seconds": times,
        "stage_calls": counts,
        "bank_sha256": default.bank.digest,
        "winner": run.row_record(default.winner),
    }
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(output, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(output))


if __name__ == "__main__":
    main()
