# Sunday 6 December 2026 team demo

## Start and rehearse

Follow the [Windows setup](../README.md#run-on-windows) on a fresh checkout. From the checkout root in PowerShell:

```powershell
$python = "$env:LOCALAPPDATA\ICS487-Team7-venv\Scripts\python.exe"
$demoTemp = Join-Path (Get-Location) '.cache\repleniq-v2-tests'
New-Item -ItemType Directory -Force -Path $demoTemp | Out-Null
$env:TEMP = $demoTemp
$env:TMP = $demoTemp
$env:TMPDIR = $demoTemp
& $python -B -m streamlit run app.py --server.address localhost --server.port 8503 --server.headless true --browser.gatherUsageStats false
```

Open http://localhost:8503/ before the demo. The launcher reuses the verified disk cache across server restarts. Give a cold rebuild several minutes and confirm the **Simulation ready** indicator. The [integration QA report](REPLENIQ_INTEGRATION_QA.md) links the automated Chrome screenshots and measured startup results.

1. **Overview and Demand & Forecast.** Confirm the SKU and product image. Show 93,254 observed units and the October Holt tolerance warning. Explain the separate roles of the retrospective benchmark and strictly as-of scenario calibration.
2. **Policy Comparison.** The default `Q=701, r=701` has **95.0013%** pooled fill at **2,344.69** cost units/path, with **32%** of paths below target. The periodic `T=1, S=1226` reaches **97.7875%** at **3,700.62** per path. Show both points and the target line. Download the candidates for this run.
3. **Trace.** Expand **Inspect how orders are triggered**, switch policies or scenario paths, and show receipts, position, quantity and due day. Position includes open orders. For the default `(Q,r)`, a position at or below 701 at the close of an operating day triggers an order for 701 units.
4. **What-if Lab.** Apply **Supplier delay**. Check the stale status before submitting. Run comparison, then show `Q=701, r=2102`, **95.0328%** fill and **4,620.76** per path. The shared bank is reused. Apply **Service stress** and run again to show **NO FEASIBLE CANDIDATE** and best fill **87.6763%**.
5. **Decision Explanation.** Compare the cost, pooled fill and share of paths below target side by side. Pooled fill is the share of all requested units supplied across the simulated paths. On the infeasible run, approval is disabled and the override picker starts empty. Select a setting, read the service-target warning, check **I accept the below-target service risk**, and select **Record override**. The recorded warning stays visible for the decision in this session. Purchasing stays with the manager.
6. **Validation & Evidence.** Select **Show default replay**. The frozen default settings show **93.18%** for `(Q,r)` and **95.25%** for `(T,S)` on 197 later operating days of observed sales under assumed inventory conditions.

Keep `results/comparison.csv`, `results/trace_qr.csv`, `results/trace_ts.csv` and `results/holdout_replay.json` available for an offline walkthrough. See [integration QA](REPLENIQ_INTEGRATION_QA.md) for final evidence.
