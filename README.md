# ReplenIQ · ICS487 Team 7 Inventory IDSS

A local replenishment planner for UCI Online Retail II stock code **85123A**, WHITE HANGING HEART T-LIGHT HOLDER. It compares daily `(Q,r)` and periodic `(T,S)` settings using a bounded cost search with a minimum aggregate fill rate. The retailer's sales are an observed demand proxy. Lead time, costs, starting inventory and the single inventory decision point are assumptions.

## Run on Windows

Open PowerShell in the checkout or extracted `ReplenIQ-v1.1.0-demo` folder. The app reads the ZIP, profiler and reference JSON from a sibling `01. Proposal` directory. The original team workspace can use its existing files. On a fresh checkout, download [UCI Online Retail II](https://archive.ics.uci.edu/dataset/502/online%2Bretail%2Bii), keep the original `online+retail+ii.zip`, and copy both files from `provenance/` into the sibling directory alongside the ZIP. Use a separate parent directory for the checkout if you already have original course sources in another `01. Proposal` folder.

The UCI ZIP must contain `online_retail_II.xlsx`. Compare the ZIP hash before first run. The app verifies the workbook hash and checks observed counts and forecast errors against the reference. The dataset is credited to Daqing Chen, DOI `10.24432/C5CG6D`, under CC BY 4.0.

| File | SHA-256 |
|---|---|
| `online+retail+ii.zip` | `572e36277c2390fbfde10664750731e0a86f55e33470d91919085f0408e67bfb` |
| `online_retail_II.xlsx` inside the ZIP | `bcbe73b35f5b7babf197fb0cb983a11f5d9ff929078d4aa53d171b1f2df2e980` |
| Verified profiler | `4b8faa7b8a4253b705a6259154fd6480d8b7eac0106a73d23c1493d632aa9d09` |

Use an existing Python 3.11 environment. To create one outside the checkout, run `py -3.11 -m venv "$env:LOCALAPPDATA\ICS487-Team7-venv"` once. Then run:

```powershell
$python = "$env:LOCALAPPDATA\ICS487-Team7-venv\Scripts\python.exe"
Get-FileHash '../01. Proposal/online+retail+ii.zip' -Algorithm SHA256
& $python --version
& $python -m pip install -r requirements.txt
$demoTemp = Join-Path (Get-Location) '.cache\repleniq-v2-tests'
New-Item -ItemType Directory -Force -Path $demoTemp | Out-Null
$env:TEMP = $demoTemp
$env:TMP = $demoTemp
$env:TMPDIR = $demoTemp
& $python -B -m pytest -q -p no:cacheprovider tests
& $python -B -m streamlit run app.py --server.address localhost --server.port 8503 --server.headless true --browser.gatherUsageStats false
```

Open **http://localhost:8503/**. The overview evaluates the defaults when the verified source is ready. Use **What-if Lab → Run comparison** after editing assumptions. Both Streamlit launchers share a verified preparation cache under `.cache/repleniq-prepared/`. A fresh cache or the original CLI path reads over one million workbook rows. A populated cache can be reused by a new server process. 

The private development workspace retains a separate rollback snapshot; it is not included in this public checkout.

To reverify the workbook and rebuild the shared preparation cache:

```powershell
& $python -B -m src.ics487_idss.prepared_cache --rebuild
```

See [startup measurements](docs/repleniq-screenshots/PERFORMANCE.md) for profiling, cache validation and rebuild controls.

The app and CLI use Calamine to read the workbook, then use the preserved profiler for cleaning and forecasting. To check the original workbook reader separately without replacing the default outputs, run:

```powershell
& $python -B -m src.ics487_idss.run --original-reader --output .cache/original-reader
```

## Evidence

`results/` contains aggregate observed daily/weekly sales, development forecasts, the reference check, scenario bank metadata, evaluated candidates, sample traces, frozen holdout replay and the run manifest. The checked-in inventory outputs describe the December 5 run. The reference JSON shipped with the release retains the aggregate sections the verifier uses. Its file hash differs from the full local reference in that historical run manifest.

See [Demo](docs/DEMO.md), [ReplenIQ integration QA](docs/REPLENIQ_INTEGRATION_QA.md), [Architecture](docs/ARCHITECTURE.md) and [Limitations](docs/LIMITATIONS.md).

[FREEZE.json](docs/FREEZE.json) records hashes of the original private v1.1.0-demo snapshot; public documentation and path metadata have been sanitized, so those documentation hashes are not public-checkout checksums. For a ZIP handoff, use `Expand-Archive` in PowerShell and compare the ZIP's `Get-FileHash -Algorithm SHA256` output with the accompanying verification JSON. The scientific engine version shown in the app is `1.0.1`.

## Academic documents

- [Final project report v2 — text extraction](docs/ReplenIQ_Final_Report_v2.txt)
- [Three-slide demo briefing — text extraction](docs/ReplenIQ_Demo_Briefing.txt)

The report v2 supersedes the earlier review draft. Text extractions are provided for accessibility and code review; they do not preserve the original Office layout, tables or diagrams. The editable Office originals are maintained separately.

This public snapshot excludes private project history and personal identifiers. The scientific engine is version 1.0.1; release testing results are recorded in the QA documentation.
