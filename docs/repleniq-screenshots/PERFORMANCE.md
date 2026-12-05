# ReplenIQ startup measurements

Measured locally on December 5, 2026 using the approved workbook and Python environment. These are individual workstation observations. Process scheduling, filesystem cache and Chrome load varied across samples.

## Preparation profile

| Stage | Original path (s) | Cache miss (s) | Cache hit in a fresh Python process (s) |
|---|---:|---:|---:|
| Archive extraction, workbook hash and reference verification | 0.73 | 0.60 | Cached provenance |
| Current source and engine hashes | — | 1.71 | 0.31 |
| Calamine workbook loading | 82.42 | 76.83 | 0 |
| Initial cleaning and aggregation | 14.88 | 12.50 | 0 |
| Retrospective Holt and seasonal-naive forecasting | 2.88 | 1.36 | 0 |
| As-of snapshot preparation | 33.40 | 21.77 | 0 |
| Rolling residual calibration | 2.19 | 2.32 | 0 |
| Cache restore and final Holt fit | — | — | 0.18 |
| **Total preparation** | **137.69** | **117.90** | **0.53** |
| Default simulation | 0.33 | 0.43 | 0.35 |
| Supplier-delay simulation | 0.29 | 0.35 | 0.41 |

Total preparation includes unclassified time and cache overhead. The snapshot stage includes 44 calls to cancellation pairing. Those calls are part of the validated as-of method and still run on a cache miss. Under the original per-process memory cache, each Streamlit server independently repeated the workbook, snapshots and fits at startup.

## Simultaneous preparation

| Two workers started together | Result |
|---|---|
| Original uncached path | **FAIL** · both workers exited 1 after 84.81 seconds overall. One hit `MemoryError` in Calamine's sheet conversion. The other could not allocate a 1.01 MiB Boolean array during as-of preparation. |
| Optimized path with an empty shared cache | **PASS** · both workers exited 0 in 84.92 seconds overall. Exactly one loaded the workbook. The waiting worker used about 1.02 seconds of CPU, and both reproduced the same full-precision result. |
| Optimized path with a populated shared cache | **PASS** · both workers exited 0 in 7.29 seconds overall including process startup. Preparation took 0.32 and 0.35 seconds respectively. |

## Browser timing definition

Chrome startup runs from navigation to the ready indicator. A same-server warm start is a new browser context on an already prepared Streamlit process. A persistent warm start is the first browser connection to a fresh Streamlit process with an existing disk cache. Navigation measures the section title, and the automated run also records time until the section's controls or charts are ready. What-if measures submit to the updated supplier-delay KPI.

| Chrome metric at 1440 × 900 | Original path (s) | Optimized path (s) |
|---|---:|---:|
| Cold startup with no prepared data | 75.88 | 106.92 |
| First browser connection to a fresh server process | 75.88 without a disk cache | 10.41 with the populated disk cache |
| New browser context on the same prepared process | 3.26 | 2.54 |
| What-if Lab navigation to section title | 1.57 | 0.52 |
| Supplier-delay submission to updated KPI | 1.12 | 1.06 |

At 1920 × 1080, the optimized same-server warm context took **2.15 s**, What-if navigation took **0.45 s**, and submission took **1.12 s**. The first browser connection to the optimized fallback process with a populated disk cache reached the original app controls in **11.73 s**.

Read [browser-qa.json](browser-qa.json) for the last measured ReplenIQ warm and interaction timings. A genuine cold rebuild still reads the workbook and computes all folds. Observed cold timing varies with workstation load.

## Cache controls

Both launchers share `.cache/repleniq-prepared/`. The content-addressed JSON stores cleaned aggregates, as-of snapshots and residuals. The cache validates source byte hashes, the verified workbook digest, engine version, preparation code hashes, the numerical dependencies, runtime and payload checksum. A hit refits the final Holt model using the restored development series. An OS lock allows one rebuild per identity, and atomic publication keeps partial files out of use.

The original ZIP, workbook digest and profiler gate still apply on a cache miss. On a hit the current ZIP is hashed and must be byte-identical to the ZIP whose workbook verified successfully. The recovered data retains the original retrospective Holt mismatch. There are no serialized executable models or transaction rows in the cache.

From the workspace root, use the Python and workspace temporary directory in [DEMO.md](../DEMO.md).

```powershell
& $python -B -m src.ics487_idss.prepared_cache --rebuild
& $python -B tools/profile_startup.py docs/repleniq-screenshots/perf-before-single.json
& $python -B tools/profile_startup.py docs/repleniq-screenshots/perf-after-warm.json --cache-dir .cache/repleniq-performance-profile
```

`REPLENIQ_DISABLE_PREPARED_CACHE=1` in the launch shell uses the original in-process preparation path. `REPLENIQ_CACHE_DIR` can isolate a measurement cache.
