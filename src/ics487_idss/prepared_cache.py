"""Persistent cache for verified, deterministic source preparation.

The envelope stores aggregates and residuals as JSON. The Holt fit is rebuilt
from the verified development series on a hit.
"""
from contextlib import contextmanager
import hashlib
from importlib.metadata import version
import json
import logging
import os
from pathlib import Path
import platform
import sys
from tempfile import NamedTemporaryFile
from time import monotonic, sleep

import pandas as pd

from . import __version__, data, forecast

CACHE_SCHEMA = 1
CACHE_DIR = Path(__file__).resolve().parents[2] / ".cache" / "repleniq-prepared"
DEPENDENCIES = ("numpy", "pandas", "scipy", "statsmodels", "python-calamine")
LOG = logging.getLogger(__name__)


def _json(value):
    return json.dumps(value, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")


def _digest(value):
    return hashlib.sha256(_json(value)).hexdigest()


def _fingerprint(archive, profiler, reference):
    return {
        "schema": CACHE_SCHEMA,
        "engine_version": __version__,
        "engine_source": {Path(module.__file__).name: data.sha256(Path(module.__file__))
                          for module in (data, forecast)},
        "dependencies": {name: version(name) for name in DEPENDENCIES},
        "runtime": [list(sys.version_info[:3]), platform.system(), platform.machine()],
        "sources": {"zip_sha256": data.sha256(archive), "profiler_sha256": data.sha256(profiler),
                    "reference_sha256": data.sha256(reference), "workbook_sha256": data.WORKBOOK_HASH},
    }


def _pack_series(series):
    return {
        "index": [stamp.isoformat() for stamp in series.index],
        "index_name": series.index.name,
        "name": series.name,
        "dtype": str(series.dtype),
        "values": series.tolist(),
    }


def _read_series(record):
    index = pd.DatetimeIndex(record["index"], name=record["index_name"])
    return pd.Series(record["values"], index=index, name=record["name"], dtype=record["dtype"])


def _payload(sales, calibration):
    panel = sales.weekly.copy()
    for column in ("week_start", "week_end"):
        panel[column] = panel[column].map(pd.Timestamp.isoformat)
    return {
        "sales": {
            "daily": _pack_series(sales.daily),
            "weekly": panel.to_dict(orient="list"),
            "development_daily": _pack_series(sales.development_daily),
            "holdout_start": sales.holdout_start.isoformat(),
            "audit": sales.audit,
            "snapshots": {key.isoformat(): _pack_series(series) for key, series in sales.development_snapshots.items()},
        },
        "calibration": {
            "series": {name: _pack_series(getattr(calibration, name)) for name in (
                "weekly", "residuals", "residual_actuals", "residual_predictions"
            )},
            "weekday_patterns": calibration.weekday_patterns,
            "share_patterns": calibration.share_patterns,
            "daily_mean": calibration.daily_mean,
        },
    }


def _restore(payload, fingerprint, archive):
    saved, cal = payload["sales"], payload["calibration"]
    audit = saved["audit"]
    sources = fingerprint["sources"]
    expected_flag = all(item["passed"] for item in audit["checks"].values())
    if (
        any(audit.get(key) != digest for key, digest in sources.items())
        or audit.get("workbook_reader") != "calamine"
        or audit.get("forecast_reference_passed") != expected_flag
        or any(not check["passed"] for key, check in audit["checks"].items()
               if not key.startswith("damped_holt."))
    ):
        raise ValueError("Cached source verification is inconsistent.")
    panel = pd.DataFrame(saved["weekly"])
    for column in ("week_start", "week_end"):
        panel[column] = pd.to_datetime(panel[column])
    sales = data.VerifiedSales(
        _read_series(saved["daily"]), panel, _read_series(saved["development_daily"]),
        pd.Timestamp(saved["holdout_start"]), audit | {"archive": str(archive)},
        {pd.Timestamp(t): _read_series(series) for t, series in saved["snapshots"].items()},
    )
    series = {name: _read_series(value) for name, value in cal["series"].items()}
    calibration = forecast.Calibration(
        **series, weekday_patterns=tuple(map(tuple, cal["weekday_patterns"])),
        share_patterns=tuple(map(tuple, cal["share_patterns"])), daily_mean=cal["daily_mean"],
        fit=forecast.fit_holt(series["weekly"].to_numpy(dtype=float)),
    )
    return sales, calibration


def _read(path, fingerprint, archive):
    try:
        record = json.loads(path.read_bytes())
        if record["fingerprint"] == fingerprint and record["payload_sha256"] == _digest(record["payload"]):
            return _restore(record["payload"], fingerprint, archive)
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as exc:
        if path.exists():
            LOG.warning("Rebuilding unreadable preparation cache %s: %s", path.name, exc)
    return None


@contextmanager
def _exclusive(lockfile, timeout=600):
    """Share one rebuild across local processes. The OS releases abandoned locks."""
    with lockfile.open("a+b") as lock:
        lock.seek(0, os.SEEK_END)
        if not lock.tell():
            lock.write(b"\0")
            lock.flush()
        if os.name == "nt":
            import msvcrt

            def acquire():
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)

            def release():
                lock.seek(0)
                msvcrt.locking(lock.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            def acquire():
                fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)

            def release():
                fcntl.flock(lock.fileno(), fcntl.LOCK_UN)

        deadline = monotonic() + timeout
        while True:
            try:
                acquire()
                break
            except OSError:
                if monotonic() >= deadline:
                    raise TimeoutError("Another process is still preparing the verified source.")
                sleep(0.1)
        try:
            yield
        finally:
            release()


def _save(path, fingerprint, sales, calibration):
    payload = _payload(sales, calibration)
    encoded = _json({"fingerprint": fingerprint, "payload_sha256": _digest(payload), "payload": payload})
    with NamedTemporaryFile(dir=path.parent, prefix="prepared-", suffix=".tmp", delete=False) as stream:
        temporary = Path(stream.name)
        stream.write(encoded)
        stream.flush()
        os.fsync(stream.fileno())
    try:
        temporary.replace(path)
    finally:
        temporary.unlink(missing_ok=True)


def prepare_verified(*, cache_dir=None, rebuild=False):
    """Use a content-addressed cache, or verify the workbook and rebuild it."""
    archive, profiler, reference = data.ARCHIVE, data.PROFILER, data.REFERENCE
    fingerprint = _fingerprint(archive, profiler, reference)
    location = Path(cache_dir or os.environ.get("REPLENIQ_CACHE_DIR") or CACHE_DIR)
    location.mkdir(parents=True, exist_ok=True)
    key = _digest(fingerprint)
    path = location / f"{key}.json"
    if not rebuild and (pair := _read(path, fingerprint, archive)) is not None:
        return pair
    with _exclusive(location / f"{key}.lock"):
        if not rebuild and (pair := _read(path, fingerprint, archive)) is not None:
            return pair
        sales = data.load_verified_sales(archive=archive)
        calibration = forecast.calibrate(sales.development_daily, sales.holdout_start, sales.development_snapshots)
        if fingerprint != _fingerprint(archive, profiler, reference):
            raise data.SourceError("The source changed during verification. Run preparation again.")
        if any(sales.audit.get(name) != digest for name, digest in fingerprint["sources"].items()):
            raise data.SourceError("The verified source does not match the cache identity.")
        _save(path, fingerprint, sales, calibration)
        return sales, calibration


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Build the verified ReplenIQ preparation cache.")
    parser.add_argument("--rebuild", action="store_true", help="Verify the original workbook and rebuild the cache.")
    args = parser.parse_args()
    sales, calibration = prepare_verified(rebuild=args.rebuild)
    print(f"Prepared {sales.audit['profile']['series_stats']['business_day_observations']} days "
          f"and {len(calibration.residuals)} development residuals.")
