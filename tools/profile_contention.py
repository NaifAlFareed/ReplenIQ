"""Start two preparation workers together and record their individual stages."""
import argparse
import json
from pathlib import Path
from subprocess import Popen
import sys
from time import perf_counter

parser = argparse.ArgumentParser()
parser.add_argument("name")
parser.add_argument("--cache-dir", type=Path)
args = parser.parse_args()
output = Path("docs/repleniq-screenshots")
script = Path(__file__).with_name("profile_startup.py")
paths = [output / f"perf-{args.name}-worker-{i}.json" for i in (1, 2)]
suffix = ["--cache-dir", str(args.cache_dir)] if args.cache_dir else []
start = perf_counter()
workers = [Popen([sys.executable, "-B", str(script), str(path), *suffix]) for path in paths]
codes = [worker.wait() for worker in workers]
report = {"elapsed_seconds": perf_counter() - start, "exit_codes": codes, "workers": [p.name for p in paths]}
(output / f"perf-{args.name}-pair.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
print(json.dumps(report))
raise SystemExit(int(any(codes)))
