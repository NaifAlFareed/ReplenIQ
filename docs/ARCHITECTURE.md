# From observed sales to recommendation

```mermaid
flowchart LR
    A[Original UCI ZIP] --> B[Hash gate and verified profiler]
    B --> C[As-of development daily sales]
    B --> D[Cleaned observed holdout]
    B --> E[Verified rolling forecast backtest]
    C --> F[Holt fit and signed residuals]
    F --> G[Shared seeded operating-day paths]
    G --> H[Q r and T S inventory simulation]
    H --> I[Fill constraint and least-cost selection]
    I --> J[Planner explains and decides]
    I --> K[Frozen family settings]
    K --> L[Counterfactual holdout replay]
    D --> L
```

## Data and forecast

The original profiler drops exact duplicates and pairs full reversals to the most recent previously processed unmatched positive line with matching normalized SKU, customer, quantity and price. Unmatched negative rows remain diagnostics. The daily denominator includes every retailer-active date, including one date with no cleaned SKU sale. The weekly calendar preserves full closures and partial boundary weeks as flagged rows. Forecast evaluation uses complete trading weeks.

The app and default CLI use the faster Calamine workbook reader with the same sheets and dtypes. The CLI can also run the original OpenPyXL reader. Both run the preserved profiler with the original expanding test protocol and compare each model's MAE and WAPE against reference tolerances of 0.05 units and 0.05 percentage points. A cleaning or seasonal-naive mismatch stops the pipeline. A local Holt mismatch is reported alongside the preserved metric and the policy comparison uses locally fitted forecasts.

The planning origin is fixed at the holdout start, with one Holt fit over complete development trading weeks using records available on 2011-04-11. Each residual uses its own transaction cutoff. For week `i` after a 26-week history, Holt fits earlier weeks as known at the start of week `i`. The target for that forecast is the sales proxy as known at the end of week `i`. This prevents later development cancellations from revising earlier forecast inputs or residual targets. The preserved October forecast benchmark separately uses the original retrospective series.

## Shared scenarios

Each path samples signed development residuals independently with replacement around the corresponding fixed-origin Holt forecast. Weekly totals are rounded to the nearest integer with ties to even and clipped at zero. The planning calendar repeats the most common development operating-week pattern. A tie uses the earliest lexicographic weekday pattern. Each path-week samples a development share vector with that same pattern and allocates its weekly total by largest remainder. Equal remainders favor the earlier weekday. Zero-unit observed weeks supply uniform shares. Days outside the operating pattern are omitted from the simulator and consume neither lead time nor holding cost. The model assumes no additional full closure in the synthetic horizon. Historical replay uses the observed retailer-active dates.

## Inventory and decision

Each day starts with due deliveries, then serves available demand, records lost units and charges holding on remaining on-hand stock. It checks inventory position (on-hand plus outstanding) at day end. Under `(Q,r)` it orders one batch when position is at or below `r`. Under `(T,S)` it begins reviews on operating day `T` and repeats each `T` days, ordering the positive gap to `S`. An order placed at the end of day `d` arrives at the start of `d + lead_time`. Lead time must be at least one operating day. Opening deliveries in config use zero-based due-day indices and incur no new order fees.

The grid uses complete development mean demand per operating day. Batch sizes cover 2, 4 and 7 mean days. Reorder points cover lead time plus 0.5, 2, 4, 7 or 10 mean days. Periodic review intervals are 1, 3 or 5 operating days, with order-up-to levels covering lead time plus review interval plus the same buffers. Round quantities to nearest units and coalesce duplicates. Beginning stock and open orders are shared.

Aggregate fill is total served divided by total demand. Zero total demand gives undefined fill and fails the service constraint. Scenario miss is the share of demand-bearing paths with fill below target. Stockout-day fraction counts days with unmet demand across all paths. Expected ordering and holding costs are averages per path. Cost per operating day divides expected cost by mean path length. The search ranks feasible candidates using exact decimal rates applied to integer order and stock-day totals, then lower scenario miss, lower average on-hand and ascending policy tuple. Cost inputs and published aggregates must be finite. On infeasibility, the displayed family alternatives rank by higher fill, lower cost and ascending policy tuple.

The default family settings are frozen before scoring the later observed-sales path. When a family has no passing configuration, the replay uses its best-service fallback and records the development feasibility flag. Replay reuses opening assumptions and expresses cost per operating day to make the longer duration explicit.
