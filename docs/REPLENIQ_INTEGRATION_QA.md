# ReplenIQ V2 integration QA

## v1.1.0-demo UX freeze · 5 December 2026

The Decision Explanation shows both policy family leaders with expected ordering and holding cost per path, pooled fill as a share of requested units, and the share of demand-bearing paths that miss the target. Decision controls follow the comparison. Below-target overrides require an explicit setting and confirmation for that setting. The warning stays beside the recorded decision when the picker changes. Decisions remain session-only.

The final regression run passed **49 tests in 13.41 seconds** on Python 3.11.18. The real-data test compared **90 candidate records and CSV values at full precision** across default, supplier delay, and service stress. It also compared the shared bank hash, winners, and complete frozen replay with the December 5 fixtures. The model and inventory engine keep version `1.0.1`.

The CLI verified **93,254 cleaned units** from the original workbook using the packaged profiler and aggregate reference in the teammate folder layout. It evaluated 30 candidates and reproduced the default recommendation. Eight aggregate exports matched byte for byte. The reference check had identical findings after verifying the two expected metadata differences, the archive path and the aggregate reference file hash.

Direct Chrome passed all six sections at **1440 × 900** and **1920 × 1080**. The larger viewport requested a dark system color scheme and the application retained a light canvas and teal approval button. The run covered approval, stale locks across navigation, blank and valid custom input, all three presets, the candidate CSV, explicit confirmation per below-target setting, the recorded warning, and frozen replay. The final browser log records errors and viewport geometry. The package includes 12 section screenshots and two warned-override captures.

A later [screenshot retake](release-screenshots/override-recapture-qa.json) completed every interaction assertion, with two console messages from a transient 404 for the Overview product image. The main passing run recorded zero browser errors and verified the image decoded at both viewports.

The first combined regression and browser attempt exhausted Windows memory. The checks were rerun separately with `OPENBLAS_NUM_THREADS=1` and `OMP_NUM_THREADS=1` for Python. Browser retests corrected a placeholder locator and reduced Chrome's process footprint. A browser interaction also exposed a checkbox display mismatch after switching candidates. The final checkbox identity is specific to both the run and setting.

See [release freeze hashes and results](FREEZE.json), [browser QA](release-screenshots/browser-qa.json), [Decision Explanation at 1440 × 900](release-screenshots/implemented-1440x900-05-decision.png) and [Decision Explanation at 1920 × 1080](release-screenshots/implemented-1920x1080-05-decision.png). The prior startup figures remain historical measurements. The source and scenario limitations below still apply.

Release checks ran from the workspace root with the pinned interpreter and the temporary directory in the demo guide. The CLI verification used a separate checkout with the shipped aggregate reference.

```powershell
& $python -B -m pytest -q --tb=short -p no:cacheprovider tests
$releaseQaOutput = Join-Path (Get-Location) '.cache/release-v110-cli'
Push-Location .cache/release-v110-git
& $python -B -m src.ics487_idss.run --output $releaseQaOutput
Pop-Location
& $python -B -m streamlit run app.py --server.address localhost --server.port 8518 --server.headless true --browser.gatherUsageStats false
$env:PYTHONPATH = Join-Path (Get-Location) '.cache/repleniq-browser-tools'
& $python -B tools/repleniq_browser_qa.py --cold-url http://localhost:8518/ --warm-url http://localhost:8518/ --reuse-startup docs/repleniq-screenshots/browser-qa.json --output docs/release-screenshots
```

## Design and scope

The supplied Figma V2 ZIP was read locally as the specification. The Streamlit implementation follows its six-section navigation, navy sidebar, teal actions, white cards, planning-item image and section hierarchy. The product PNG and favicon are byte-identical to the export. The product image is representative and the original SKU appearance is unverified. Streamlit widgets, tables and charts implement the controls and connect to the existing Python engine.

All six sections share a completed run, a separate editable draft and a session decision. Applying a preset edits assumptions. Submitting runs the engine. Editing a draft immediately locks decisions and CSV export and keeps the last successful results visibly marked as stale. A fresh infeasible run permits a warned human override and disables approval. The default historical replay is frozen independently of active what-if settings.

## Recovery

`.baseline/v1.0.1/` preserves 36 pre-redesign files with a SHA-256 inventory. Its separate launcher points to the same approved sibling sources and reproduced the original default in a real-data Streamlit AppTest. The old app remains available at localhost:8504 when the fallback server is running.

```powershell
& $python -B -m streamlit run .baseline/v1.0.1/launch_baseline.py --server.address localhost --server.port 8504 --server.headless true --browser.gatherUsageStats false
```

The wrapper sets the nested snapshot's source paths and opts into the same verified disk cache as ReplenIQ. Set `REPLENIQ_DISABLE_PREPARED_CACHE=1` in its launch shell to run the saved app using its original preparation path. The 36 archived files retain their original bytes.

## Full-precision December 5 parity targets

`.baseline/v1.0.1/parity.json` was generated with the preserved engine and December 5 scenario bank. It includes all 90 candidate rows across the three cases.

| Case | Result | Pooled fill, fraction | Expected cost/path |
|---|---|---:|---:|
| Default | (Q,r) Q=701, r=701 | 0.9500132395775104 | 2344.6850000000004 |
| Supplier delay | (Q,r) Q=701, r=2102 | 0.9503284676134716 | 4620.76 |
| Service stress | No feasible candidate | Best 0.8767626501010831 | |

Bank SHA-256 `2998e1b5ed4a0cd04949114c4431656176b0b237e8025c01d74736abfd28741d`. The frozen replay stays at 93.18% for the default continuous setting and 95.25% for its periodic alternative. The retrospective Holt tolerance check remains failed and disclosed. Observed sales proxy demand, and the replay uses assumed inventory conditions.

## Executed checks

| Check | Result |
|---|---|
| Complete pytest suite | **PASS**, 49 passed in 23.87 seconds on the populated cache |
| Real-data Streamlit integration | **PASS**, six sections, exact equality of all 90 candidate records and exported CSV values, shared bank, stale locks across navigation, blank input, failed run recovery, source unavailable, warned override, trace and frozen replay |
| Direct Chrome Playwright | **PASS** at 1440 × 900 and 1920 × 1080. All three presets, custom and blank input, cross-section stale locks, approval, warned override, candidate download and frozen replay. Zero browser errors in the final run. |
| CLI rerun | **PASS**, 93,254 cleaned units, 30 evaluated candidates and identical default recommendation. Nine regenerated scientific exports matched their December 5 counterparts byte for byte. |
| Snapshot integrity | **PASS**, all 36 saved files matched the recorded hashes. Original engine and result files also matched. |
| Baseline launcher AppTest | **PASS**, original app evaluated the real default and returned 0.9500132395775104 fill and 2344.6850000000004 cost/path |
| Local health | **PASS**, HTTP 200 with body `ok` on both 8503 and 8504 |
| October Holt reproduction | **FAIL**, historical mismatch remains disclosed |

## Startup and direct browser QA

The [startup report](repleniq-screenshots/PERFORMANCE.md) contains per-stage timings, samples from fresh Chrome connections and the two-worker contention experiment. Both uncached workers failed under concurrent workbook preparation. The shared cache allowed two processes to finish with one workbook read. It retained full-precision parity and a rebuild path to the verified UCI workbook.

Python Playwright launched installed Chrome directly. The Figma V2 export ran on a separate local Vite instance. Both implementations were captured at **1440 × 900** and **1920 × 1080**, with all six sections at each size. The [automated log](repleniq-screenshots/browser-qa.json) records exact actions, readiness timings, viewport geometry and browser errors.

| Viewport | ReplenIQ overview | Figma V2 overview |
|---|---|---|
| 1440 × 900 | [Implemented](repleniq-screenshots/implemented-1440x900-01-overview.png) | [Reference](repleniq-screenshots/figma-v2-1440x900-01-overview.png) |
| 1920 × 1080 | [Implemented](repleniq-screenshots/implemented-1920x1080-01-overview.png) | [Reference](repleniq-screenshots/figma-v2-1920x1080-01-overview.png) |

Reviewed the matched viewport captures for hierarchy, spacing, navigation, charts and content overflow. The reference uses a flush header and custom prototype panels. The Streamlit adaptation uses a bordered header and native data controls, with real charts in the Demand & Forecast section. Native controls and longer explanations can extend below the fold, especially at 1440 × 900. The automation exercised them through scrolling.

Browser review exposed native radio dots, oversized nested headings, pale action contrast, a cramped summary grid, and a fill chart compressed against the upper end of a 0–100 axis. The updated sidebar uses the rendered radio selectors and export icons, heading sizes are scoped to Streamlit's markup, and the presentation teal brings white action text from about 4.41:1 to 5.15:1. The summary tables use four compact columns, and the fill points share a scale with the target line. Replay fill is visible above the grid. Sidebar text against navy is about 7.33:1 in the applied palette.

A rapid preset-to-submit sequence exposed an obsolete-widget event. Presets now advance a draft generation, and callbacks from previous generations are ignored. The browser tests await the new inputs and submit control. Earlier browser failures and exploratory measurements are retained as separate JSON files in `repleniq-screenshots/`.

The final regression suite executed **49 tests**. The real-data test checked all 90 candidate rows at full precision for default, supplier delay and infeasible settings, including exported CSV values and replay consistency. The original engine, historical results and baseline snapshot matched their saved hashes. The browser produced 24 matched section screenshots and two extra captures of the warned override.

## Commands

Use the workspace temporary directory and interpreter defined in [DEMO.md](DEMO.md).

```powershell
& $python -B -m pytest -q -p no:cacheprovider tests
& $python -B -m src.ics487_idss.run --output .cache/repleniq-v2-tests/cli
Invoke-WebRequest -UseBasicParsing -Uri 'http://localhost:8503/_stcore/health' -TimeoutSec 10
Invoke-WebRequest -UseBasicParsing -Uri 'http://localhost:8504/_stcore/health' -TimeoutSec 10
```

Playwright was installed into `.cache/repleniq-browser-tools` and used the installed Chrome executable. With the local Figma preview running and the workspace temporary-directory variables set, reproduce the browser run as follows.

```powershell
$env:PYTHONPATH = Join-Path (Get-Location) '.cache\repleniq-browser-tools'
& $python -B tools/repleniq_browser_qa.py --cold-url http://localhost:8512/ --warm-url http://localhost:8517/ --reference-url http://localhost:8514/
```

For a true cold sample, give the cold server an empty measurement-specific cache directory and point the warm server at that same directory. Use `--reuse-startup` with an earlier browser JSON report when retaking screenshots without changing the original startup measurements.
