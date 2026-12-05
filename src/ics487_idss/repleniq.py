"""ReplenIQ presentation over the validated local Python engine."""
from dataclasses import asdict
from html import escape
import os
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

from . import __version__
from .data import ARCHIVE, PROFILER, REFERENCE, SourceError, load_verified_sales
from .forecast import calibrate
from .inventory import simulate
from .prepared_cache import prepare_verified
from .repleniq_state import FIELDS, draft_values, parse_draft
from .run import evaluate, holdout_replay, read_defaults, row_record
from .search import service_rank

ASSETS = Path(__file__).resolve().parents[2] / "assets"
PAGES = {
    "Overview": ("Decision overview", "Review the recommendation, risk, and next action."),
    "Demand & Forecast": ("Demand & Forecast", "Understand the observed data, forecast benchmark, and uncertainty."),
    "Policy Comparison": ("Policy Comparison", "Compare expected cost, service, and inventory performance."),
    "What-if Lab": ("What-if Lab", "Change manager assumptions and run the Python comparison."),
    "Decision Explanation": ("Decision Explanation", "Trace the recommendation and record human judgment."),
    "Validation & Evidence": ("Validation & Evidence", "Review frozen replay, source verification, and limitations."),
}
FAMILIES = {"Q,r": "Continuous Review", "T,S": "Periodic Review"}
PRESETS = {
    "Default planning": {},
    "Supplier delay": {"lead_time": 5},
    "Service stress": {"lead_time": 5, "initial_inventory": 0, "target": 1.0},
}


@st.cache_resource(show_spinner=False)
def prepare(source_signature):
    if os.environ.get("REPLENIQ_DISABLE_PREPARED_CACHE") != "1":
        return prepare_verified()
    sales = load_verified_sales()
    return sales, calibrate(sales.development_daily, sales.holdout_start, sales.development_snapshots)


def pct(value, digits=4):
    return "N/A" if value is None else f"{value:.{digits}%}"


def money(value):
    return f"{value:,.2f}"


def mark(content):
    st.markdown(content, unsafe_allow_html=True)


def heading(label, title, description=""):
    description = f'<p class="muted">{escape(description)}</p>' if description else ""
    mark(f'<div class="eyebrow">{escape(label)}</div><h2 class="rq-h2">{escape(title)}</h2>{description}')


def metrics(items, style=""):
    cells = "".join(
        f'<div class="rq-metric"><span>{escape(label)}</span><strong>{escape(str(value))}</strong>'
        f'<small>{escape(detail)}</small></div>' for label, value, detail in items
    )
    mark(f'<div class="rq-metrics {style}">{cells}</div>')


def go(page):
    st.session_state.section = page


def nav_button(label, page, *, primary=False):
    st.button(label, on_click=go, args=(page,), type="primary" if primary else "secondary")


def sidebar():
    with st.sidebar:
        mark('<div class="rq-brand"><span class="rq-logo">'
             '<svg aria-hidden="true" width="25" height="25" viewBox="0 0 24 24" fill="none" '
             'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
             '<path d="m21 8-9 5-9-5"/><path d="M3 8l9-5 9 5v8l-9 5-9-5Z"/><path d="M12 13v8"/></svg>'
             '<svg aria-hidden="true" width="14" height="14" viewBox="0 0 24 24" fill="none" '
             'stroke="currentColor" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">'
             '<path d="M5 12h14"/><path d="m13 6 6 6-6 6"/></svg></span>'
             '<div><strong>Replen<b>IQ</b></strong>'
             '<small>Intelligent Inventory Planning</small></div></div>'
             '<div class="rq-tagline">Forecast. Compare. Decide.</div>')
        page = st.radio("Sections", tuple(PAGES), key="section", label_visibility="collapsed")
        state = st.session_state
        decision = state.get("judgment") or ("Pending", "")
        mark(f'<div class="rq-sidebar-context"><div class="eyebrow">Planning scope</div>'
             f'<strong>1 product</strong><small>{state.defaults["horizon_weeks"]}-week horizon</small>'
             f'<div class="rq-sidebar-decision">Decision <b>{escape(decision[0])}</b></div></div>'
             f'<div class="rq-footer">ICS487 · Team 7 <span>KFUPM</span><small>Engine version {__version__}</small></div>')
    return page


def topbar(page, status, detail, tone):
    title, subtitle = PAGES[page]
    mark(f'<header class="rq-topbar"><div><div class="eyebrow">ReplenIQ / {escape(page)}</div>'
         f'<h1>{escape(title)}</h1><p>{escape(subtitle)}</p></div>'
         f'<div class="rq-status {tone}" role="status"><i></i><div><strong>{escape(status)}</strong>'
         f'<small>{escape(detail)}</small></div></div></header>')


def scenario_context(run, stale):
    settings = run.settings
    preset = next((name for name, changes in PRESETS.items() if settings == (st.session_state.defaults | changes)), "Custom planning")
    title = "Last completed run · Results stale" if stale else f"Active scenario · {preset}"
    tone = "warning" if stale else ("danger" if run.winner is None else "success")
    tag = "Run comparison" if stale else ("Infeasible" if run.winner is None else "Simulated result")
    mark(f'<div class="rq-context {tone}"><div><strong>{escape(title)}</strong>'
         f'<small>Run {st.session_state.run_id:03} · Lead {settings["lead_time"]} operating days · '
         f'Starting stock {settings["initial_inventory"]:,} · Target {pct(settings["target"])} · '
         f'{len(run.bank.paths)} shared paths</small></div><span class="rq-badge {tone}">{tag}</span></div>')


def draft_change(revision, key):
    state = st.session_state
    if revision != state.draft_revision:
        return
    state.draft[key] = state[f"draft_{revision}_{key}"]
    state.judgment = None
    state.run_error = None


def apply_preset(name):
    state = st.session_state
    state.draft = draft_values(state.defaults | PRESETS[name])
    state.draft_revision += 1
    state.judgment = None
    state.run_error = None


def trigger(policy):
    first, level = policy.interval_or_quantity, policy.level
    if policy.family == "Q,r":
        return f"At operating-day close, if inventory position is at or below {level:,} units, order {first:,} units."
    return f"Every {first} operating day(s), order enough to raise inventory position to {level:,} units."


def product(run):
    with st.container(key="rq_product"):
        picture, copy, horizon = st.columns([1.1, 5, 2], vertical_alignment="center")
        with picture:
            st.image(str(ASSETS / "white-heart-holder.png"), width=116)
        with copy:
            heading("Planning item", "White Hanging Heart T-Light Holder")
            mark('<div class="rq-product-meta">SKU <strong>85123A</strong> · Decorative Giftware</div>'
                 '<div class="rq-source">UCI Online Retail II · UK online retailer</div>'
                 '<p class="muted rq-image-note">Representative product image. Original SKU appearance unverified.</p>')
        with horizon:
            mark(f'<div class="rq-horizon"><span>Planning horizon</span><strong>{run.settings["horizon_weeks"]} weeks</strong>'
                 '<small>Operating-day review</small></div>')


def risk(row, target):
    margin = (row.aggregate_fill - target) * 100
    notes = []
    if margin < 0.1:
        notes.append(f"Pooled fill exceeds the target by {margin:.4f} percentage points.")
    if row.scenario_miss >= 0.20:
        notes.append(f"{pct(row.scenario_miss, 0)} of demand-bearing paths fall below target.")
    if notes:
        mark('<div class="rq-note warning" role="status"><strong>Service risk</strong><p>'
             + escape(" ".join(notes)) + '</p></div>')


def result_summary(run, stale=False, compact=False):
    winner = run.winner
    if winner is None:
        best = min(run.rows, key=service_rank)
        st.error(f"NO FEASIBLE CANDIDATE · Best tested fill {pct(best.aggregate_fill)} "
                 f"against a {pct(run.settings['target'])} target.")
        return
    policy = winner.policy
    tone = "warning" if stale else "success"
    badge = "Stale result" if stale else "Meets simulated aggregate target"
    with st.container(key="rq_hero_compact" if compact else "rq_hero"):
        if compact:
            left, right = st.container(), None
        else:
            left, right = st.columns([3, 1.15], gap="large")
        with left:
            mark(f'<div class="rq-hero-title"><div><div class="eyebrow teal">Recommended replenishment policy</div>'
                 f'<h2 class="rq-h2">{FAMILIES[policy.family]} <em>({policy.family})</em></h2></div>'
                 f'<span class="rq-badge {tone}">{badge}</span></div>')
            names = ("Reorder quantity (Q)", "Reorder point (r)") if policy.family == "Q,r" else ("Review interval (T)", "Order-up-to (S)")
            metrics([
                (names[0], f"{policy.interval_or_quantity:,}", "units" if policy.family == "Q,r" else "operating days"),
                (names[1], f"{policy.level:,}", "units"),
                ("Expected cost", money(winner.expected_cost), "cost units/path"),
                ("Aggregate fill rate", pct(winner.aggregate_fill), f"Target {pct(run.settings['target'], 2)}"),
            ], "rq-hero-metrics")
            mark('<div class="rq-rule"><span class="eyebrow">Ordering rule</span><p>'
                 + escape(trigger(policy)) + '</p></div>')
        passing = f"{sum(row.feasible for row in run.rows)} of {len(run.rows)} evaluated candidates meet the pooled service target."
        if right is not None:
            with right:
                with st.container(key="rq_why"):
                    heading("Why this policy?", "Lowest passing cost")
                    st.write(passing)
                    nav_button("Review decision logic →", "Decision Explanation")
                    st.caption("Bounded candidate search on shared demand paths.")
        else:
            st.caption(passing)
    if compact:
        risk(winner, run.settings["target"])


def cost_bars(leaders):
    largest = max(row.expected_cost for row in leaders)
    for row in leaders:
        width = row.expected_cost / largest * 100 if largest else 0
        tone = "bar-teal" if row.policy.family == "Q,r" else "bar-navy"
        mark(f'<div class="rq-bar-row"><span>{FAMILIES[row.policy.family]}</span>'
             f'<div class="rq-bar-track"><div class="{tone}" style="width:{width:.5f}%"></div></div>'
             f'<strong>{money(row.expected_cost)}</strong></div>')


def overview(run, stale):
    product(run)
    scenario_context(run, stale)
    result_summary(run, stale)
    if run.winner:
        metrics([
            ("Expected cost", money(run.winner.expected_cost), "cost units per path"),
            ("Aggregate fill rate", pct(run.winner.aggregate_fill), "pooled simulated service"),
            ("Average on-hand inventory", f"{run.winner.average_on_hand:,.1f}", "units"),
            ("Below-target scenarios", pct(run.winner.scenario_miss, 0), "demand-bearing paths"),
        ], "rq-kpis")
        risk(run.winner, run.settings["target"])
    chart, alternate = st.columns([1.15, 1])
    with chart:
        with st.container(key="rq_cost_card"):
            heading("Measured policy results", "Cost comparison", "Expected ordering and holding cost per simulated path.")
            cost_bars(run.leaders)
    with alternate:
        with st.container(key="rq_alt_card"):
            heading("Decision context", "The alternative")
            other = next(row for row in run.leaders if not run.winner or row.policy.family != run.winner.policy.family)
            st.markdown(f"**{other.policy.label}**")
            metrics([
                ("Pooled fill", pct(other.aggregate_fill), "passes target" if other.feasible else "fails target"),
                ("Below target", pct(other.scenario_miss, 0), "paths"),
                ("Cost/path", money(other.expected_cost), "cost units"),
            ], "rq-mini")
            nav_button("Compare both policies →", "Policy Comparison")
    c, d = st.columns(2)
    with c:
        nav_button("Explore what-if", "What-if Lab")
    with d:
        nav_button("Review decision", "Decision Explanation", primary=True)


def forecast(sales, run, calibration):
    profile = sales.audit["profile"]
    stats = profile["series_stats"]
    metrics([
        ("Observed units", f'{stats["total_units"]:,.0f}', "cleaned sales proxy"),
        ("Retailer-active days", stats["business_day_observations"], "calendar from retailer activity"),
        ("Complete trading weeks", stats["model_eligible_complete_trading_weeks"], "eligible for modeling"),
        ("Development residuals", len(calibration.residuals), "strictly as-of"),
    ], "rq-kpis")
    observed, model = st.columns(2)
    with observed:
        with st.container(key="rq_history"):
            heading("Observed data", "Historical weekly sales", "Retailer sales proxy. Historical unmet demand is unknown.")
            st.line_chart(sales.weekly.set_index("week_start")["units"], color="#07877c", height=245)
    with model:
        with st.container(key="rq_forecast"):
            heading("Model output", "Forecast uncertainty", "Fixed-origin Holt and the active bank's weekly demand percentiles.")
            samples = pd.DataFrame([path.weekly_totals for path in run.bank.paths])
            lines = pd.DataFrame({
                "Holt forecast": run.bank.weekly_forecasts,
                "Synthetic P10": samples.quantile(0.10),
                "Synthetic P90": samples.quantile(0.90),
            })
            lines.index = pd.RangeIndex(1, len(lines) + 1, name="Planning week")
            st.line_chart(lines, color=["#142d45", "#07877c", "#8aa5ba"], height=245)
    with st.container(key="rq_accuracy"):
        heading("Forecasting benchmark", "Model accuracy", "Chronological benchmark on retrospectively cleaned sales. MAE is in units/week.")
        benchmark = profile["weekly_forecast_validation"]
        st.caption(f"{benchmark['n_holdout_weeks_compared']} common weeks · {benchmark['holdout_start']} to {benchmark['holdout_end']}")
        st.dataframe([
            {"Model": label, "WAPE": f"{benchmark[name]['WAPE_pct']:.4f}%", "MAE": round(benchmark[name]["MAE"], 4)}
            for name, label in (("damped_holt", "Damped Holt"), ("seasonal_naive", "Prior-year same-week naive"))
        ], hide_index=True)
        if not sales.audit["forecast_reference_passed"]:
            checks = sales.audit["checks"]
            st.warning(f"Reference tolerance not met. October Holt reference "
                       f"{checks['damped_holt.MAE']['reference']:.2f} MAE and "
                       f"{checks['damped_holt.WAPE_pct']['reference']:.2f}% WAPE.")
        st.caption("The planning bank uses signed errors from development folds. Each forecast fit uses records "
                   "available at its week start. The target uses records available at week end.")


def candidate_csv(run):
    return pd.DataFrame(row_record(row) for row in run.rows).to_csv(index=False)


def download(run, stale):
    if stale:
        st.info("Run comparison to export results for the current inputs.")
        return
    run_id = st.session_state.run_id
    st.download_button("Download candidates CSV", candidate_csv(run),
                       f"repleniq-run-{run_id:03}-{run.bank.digest[:8]}.csv", "text/csv",
                       on_click="ignore", key=f"candidate_export_{run_id}")


def leaders_frame(run):
    return pd.DataFrame([
        {"Policy": row.policy.label, "Pooled fill": pct(row.aggregate_fill),
         "Expected cost/path": round(row.expected_cost, 2), "Feasibility": "Pass" if row.feasible else "Fail",
         "Below target": pct(row.scenario_miss, 0), "Mean on-hand": round(row.average_on_hand, 1)}
        for row in run.leaders
    ])


def compact_leaders(run):
    return leaders_frame(run)[["Policy", "Pooled fill", "Expected cost/path", "Feasibility"]].rename(
        columns={"Pooled fill": "Fill", "Expected cost/path": "Cost/path", "Feasibility": "Target"}
    )


def trace(run):
    with st.expander("Inspect how orders are triggered"):
        key = st.session_state.run_id
        a, b = st.columns(2)
        options = [row.policy for row in run.rows]
        with a:
            policy = st.selectbox("Trace policy", options, format_func=lambda candidate: candidate.label,
                                  index=options.index(run.winner.policy) if run.winner else options.index(run.leaders[0].policy),
                                  key=f"trace_policy_{key}")
        with b:
            path = st.selectbox("Shared demand path", run.bank.paths, format_func=lambda item: item.id, key=f"trace_path_{key}")
        result = simulate(path.demand, policy, run.assumptions, trace=True)
        frame = pd.DataFrame(asdict(day) for day in result.trace)
        st.caption(f"{policy.label} · {path.id} · {trigger(policy)}")
        st.line_chart(frame.set_index("operating_day")[["demand", "end_on_hand"]], color=["#142d45", "#07877c"], height=180)
        st.dataframe(frame, hide_index=True)
        st.caption("Receipts arrive before demand. Inventory position includes on-hand units and open orders.")


def policy_cards(run):
    for column, row in zip(st.columns(2), run.leaders, strict=True):
        with column:
            with st.container(key=f"rq_policy_{row.policy.family[0]}"):
                heading(FAMILIES[row.policy.family], row.policy.label, trigger(row.policy))
                mark(f'<span class="rq-badge {"success" if row.feasible else "warning"}">'
                     f'{"Passes target" if row.feasible else "Below target"}</span>')
                metrics([
                    ("Expected cost", money(row.expected_cost), "cost units/path"),
                    ("Pooled fill", pct(row.aggregate_fill), "of units requested"),
                    ("Below-target paths", pct(row.scenario_miss, 0), "of demand-bearing paths"),
                ], "rq-mini")


def policies(run, stale):
    scenario_context(run, stale)
    policy_cards(run)
    with st.container(key="rq_comparison"):
        heading("Shared scenario results", "Cost versus service", "Each point is the best passing setting in its family, or its highest-fill fallback.")
        points = pd.DataFrame([{"Family": FAMILIES[row.policy.family], "Fill (%)": 100 * row.aggregate_fill,
                                "Cost/path": row.expected_cost} for row in run.leaders if row.aggregate_fill is not None])
        if not points.empty:
            domain_start = min(points["Fill (%)"].min(), run.settings["target"] * 100)
            fill_scale = alt.Scale(domain=[max(0, domain_start - 2), 100], zero=False)
            dots = alt.Chart(points).mark_circle(size=165).encode(
                x=alt.X("Fill (%):Q", scale=fill_scale, title="Pooled fill (%)"),
                y=alt.Y("Cost/path:Q", title="Expected cost per path"),
                color=alt.Color("Family:N", scale=alt.Scale(range=["#07877c", "#142d45"])),
                tooltip=["Family", alt.Tooltip("Fill (%):Q", format=".4f"), alt.Tooltip("Cost/path:Q", format=",.2f")],
            )
            target = alt.Chart(pd.DataFrame({"Target": [run.settings["target"] * 100]})).mark_rule(
                color="#b66c09", strokeDash=[5, 4]).encode(
                    x=alt.X("Target:Q", scale=fill_scale, title="Pooled fill (%)"), tooltip=["Target"]
                )
            st.altair_chart((target + dots).properties(height=225), width="stretch")
            st.caption("Dashed line marks the selected pooled fill target.")
        else:
            st.info("Pooled fill is unavailable because every path has zero demand.")
        st.dataframe(leaders_frame(run), hide_index=True)
    trace(run)
    with st.expander("All tested settings"):
        st.dataframe(pd.DataFrame(row_record(row) for row in run.rows), hide_index=True)
    download(run, stale)


def run_draft(calibration, revision):
    state = st.session_state
    if revision != state.draft_revision:
        return
    try:
        settings = parse_draft(state.draft, state.defaults)
        with st.spinner("Evaluating both policy families on shared demand paths…", show_time=True):
            result = evaluate(calibration, settings)
    except ValueError as exc:
        state.run_error = str(exc)
        state.judgment = None
        return
    state.previous = state.active
    state.active = result
    state.run_id += 1
    state.judgment = None
    state.run_error = None


def what_if(run, stale, error, calibration):
    scenario_context(run, stale)
    settings_col, results_col = st.columns([1.5, 1], gap="medium")
    with settings_col:
        with st.container(key="rq_inputs"):
            heading("Manager assumptions", "Test a planning scenario", "Presets populate the input fields. Run comparison evaluates them.")
            presets = st.columns(3)
            for column, name in zip(presets, PRESETS, strict=True):
                with column:
                    st.button(name, on_click=apply_preset, args=(name,))
            fields = st.columns(2)
            revision = st.session_state.draft_revision
            for i, (key, (label, units, *_)) in enumerate(FIELDS.items()):
                widget = f"draft_{revision}_{key}"
                if widget not in st.session_state:
                    st.session_state[widget] = st.session_state.draft[key]
                with fields[i % 2]:
                    st.text_input(label, help=units or None, key=widget, on_change=draft_change, args=(revision, key))
                    if units:
                        st.caption(units)
            st.caption(f"{run.settings['horizon_weeks']}-week horizon · Opening deliveries: "
                       f"{len(run.settings['initial_arrivals'])}")
            if error:
                st.error(error)
            st.button("Run comparison", type="primary", disabled=bool(error),
                      key=f"run_comparison_{revision}", on_click=run_draft, args=(calibration, revision))
    with results_col:
        heading("Last completed run" if stale else "Active simulation", "What-if result")
        result_summary(run, stale, compact=True)
        st.dataframe(compact_leaders(run), hide_index=True)
    previous = st.session_state.previous
    if previous is not None:
        with st.container(key="rq_changes"):
            heading("What-if comparison", "What changed since the previous run")
            changed = [f"{FIELDS[key][0]} {draft_values(previous.settings)[key]} → {draft_values(run.settings)[key]}"
                       for key in FIELDS if previous.settings[key] != run.settings[key]]
            st.write(", ".join(changed) if changed else "Same manager inputs.")
            st.caption("Shared demand paths reused." if previous.bank.digest == run.bank.digest else "Demand scenario bank changed.")
            st.dataframe([
                {"Family": FAMILIES[after.policy.family], "Previous setting": before.policy.label,
                 "Current setting": after.policy.label,
                 "Fill before": pct(before.aggregate_fill), "Fill after": pct(after.aggregate_fill),
                 "Cost/path before": round(before.expected_cost, 2), "Cost/path after": round(after.expected_cost, 2)}
                for before, after in zip(previous.leaders, run.leaders, strict=True)
            ], hide_index=True)


def record_decision(action, run_id, selected=None):
    """Recheck the active run when a decision event reaches the server."""
    state = st.session_state
    if state.run_id != run_id or state.run_error:
        return
    run = state.active
    try:
        matching_inputs = parse_draft(state.draft, state.defaults) == run.settings
    except ValueError:
        return
    if not matching_inputs or (action == "Approved" and not (run.winner and run.winner.feasible)):
        return
    if action == "Overridden":
        row = next((row for row in run.rows if row.policy.label == selected), None)
        if row is None or state.get(f"override_choice_{run_id}") != selected:
            return
        if not row.feasible and not state.get(f"override_confirm_{run_id}_{selected}"):
            return
    state.judgment = action, selected or ""


def clear_override_confirmation(run_id):
    state = st.session_state
    selected = state.get(f"override_choice_{run_id}")
    state.pop(f"override_confirm_{run_id}_{selected}", None)


def explanation(run, stale):
    scenario_context(run, stale)
    with st.container(key="rq_explain"):
        target = pct(run.settings["target"], 2)
        label = "Last completed recommendation" if stale else "Recommendation"
        heading(label, run.winner.policy.label if run.winner else "No feasible candidate",
                f"{sum(row.feasible for row in run.rows)} of {len(run.rows)} tested settings meet the {target} target on "
                f"{len(run.bank.paths)} shared demand paths. "
                + ("This setting has the lowest expected passing cost." if run.winner else "Approval is unavailable."))
        if run.winner:
            risk(run.winner, run.settings["target"])
    policy_cards(run)
    mark('<p class="rq-fill-definition">Pooled fill is the share of all requested units supplied from stock '
         'across the simulated paths. The below-target percentage counts individual demand-bearing paths '
         'that miss the selected target.</p>')
    with st.container(key="rq_judgment"):
        heading("Human decision", "Record your decision", "Session only. Purchasing stays with the manager.")
        id_ = st.session_state.run_id
        approve, decline = st.columns(2)
        with approve:
            st.button("Approve recommendation", type="primary", disabled=stale or not (run.winner and run.winner.feasible),
                      on_click=record_decision, args=("Approved", id_, run.winner.policy.label if run.winner else None))
        with decline:
            st.button("Decline", disabled=stale, on_click=record_decision, args=("Declined", id_))
        labels = {row.policy.label: row for row in run.rows}
        selected = st.selectbox("Choose an evaluated setting", tuple(labels), index=None,
                                placeholder="Select a setting for an override", disabled=stale,
                                key=f"override_choice_{id_}", on_change=clear_override_confirmation, args=(id_,))
        row = labels.get(selected)
        confirmed = False
        if row is not None and not stale:
            st.caption(f"{pct(row.aggregate_fill)} pooled fill · {money(row.expected_cost)} cost units/path.")
            if not row.feasible:
                st.warning(f"This override fails the {target} service target.")
                confirmed = st.checkbox("I accept the below-target service risk",
                                        key=f"override_confirm_{id_}_{selected}")
        st.button("Record override", disabled=stale or row is None or not (row.feasible or confirmed),
                  on_click=record_decision, args=("Overridden", id_, selected))
        if stale:
            st.info("Run a comparison for the current inputs to enable decisions.")
        elif st.session_state.judgment:
            action, selection = st.session_state.judgment
            decision = f"{action} · Run {id_:03}" + (f" · {selection}" if selection else "")
            if action == "Overridden" and not labels[selection].feasible:
                st.warning(f"{decision}. Recorded override misses the {target} service target "
                           f"with {pct(labels[selection].aggregate_fill)} pooled fill.")
            elif action == "Declined":
                st.info(decision)
            else:
                st.success(decision)
    with st.expander("How settings were ranked"):
        st.write("Each setting uses the same demand paths. ReplenIQ filters by pooled fill and ranks passing settings "
                 "by expected cost. The cards show each family's lowest-cost passing setting or its highest-fill fallback.")
        st.caption("Exact cost ties favor fewer below-target paths, lower average on-hand inventory, then policy and parameter order.")


def validation(sales, run, stale):
    scenario_context(run, stale)
    measured, historical = st.columns(2)
    with measured:
        with st.container(key="rq_evidence_sim"):
            heading("Simulation evidence", "Active comparison")
            st.dataframe(compact_leaders(run), hide_index=True)
            st.caption(f"Scenario bank SHA-256 {run.bank.digest}")
            download(run, stale)
    with historical:
        with st.container(key="rq_evidence_replay"):
            heading("Observed sales proxy", "Frozen historical replay")
            if st.button("Show default replay"):
                st.session_state.frozen_replay = holdout_replay(sales, st.session_state.default_run)
            replay = st.session_state.get("frozen_replay")
            if replay is not None:
                st.caption(f"{replay['start']} to {replay['end']} · {replay['operating_days']} operating days · Frozen default settings")
                metrics([
                    (FAMILIES[row["family"]], pct(row["aggregate_fill"], 2), f'{money(row["cost_per_day"])} cost units/day')
                    for row in replay["rows"]
                ], "rq-replay-metrics")
                st.dataframe([
                    {"Frozen policy": row["policy"], "Replay fill": pct(row["aggregate_fill"], 2),
                     "Replay cost/day": round(row["cost_per_day"], 2), "Replay unmet units": row["unmet"]}
                    for row in replay["rows"]
                ], hide_index=True)
            st.caption("Counterfactual inventory replay on later observed sales under the assumed conditions.")
    with st.container(key="rq_source_evidence"):
        heading("Source verification", "Evidence and limitations")
        st.write(f"Workbook SHA-256 {sales.audit['workbook_sha256']}")
        st.write(f"ZIP SHA-256 {sales.audit['zip_sha256']}")
        if not sales.audit["forecast_reference_passed"]:
            st.warning("Reference tolerance not met for the retrospective October Holt comparison. See Demand & Forecast.")
        st.markdown(
            "- One SKU and one assumed inventory decision point.\n"
            "- Observed sales proxy demand. Actual inventory, stockouts and supplier costs are unavailable.\n"
            "- The simulated bank and frozen replay measure different paths. The pooled target does not guarantee service on each path.\n"
            "- Approval and overrides stay in the current session."
        )


def main():
    st.set_page_config(page_title="ReplenIQ · Intelligent Inventory Planning", page_icon=str(ASSETS / "favicon.png"),
                       layout="wide", initial_sidebar_state="expanded")
    mark("<style>" + (ASSETS / "repleniq.css").read_text(encoding="utf-8") + "</style>")
    state = st.session_state
    if "defaults" not in state:
        state.defaults = read_defaults()
        state.draft = draft_values(state.defaults)
        state.judgment = None
        state.run_error = None
    if "draft_revision" not in state:
        state.draft_revision = 0
    page = sidebar()
    header = st.empty()
    try:
        signature = tuple((path.stat().st_size, path.stat().st_mtime_ns) for path in (ARCHIVE, PROFILER, REFERENCE))
        if state.get("source_signature") != signature:
            with header.container():
                topbar(page, "Loading", "Preparing source and default comparison", "neutral")
            with st.spinner("Verifying the source and preparing the development forecast…", show_time=True):
                sales, calibration = prepare(signature)
                state.default_run = evaluate(calibration, state.defaults)
            state.source_signature = signature
            state.run_id = 1
            state.active = state.default_run
            state.previous = None
            state.judgment = None
            state.run_error = None
            state.frozen_replay = None
        else:
            sales, calibration = prepare(signature)
    except (SourceError, OSError, ValueError) as exc:
        with header.container():
            topbar(page, "Unavailable", "Source preparation failed", "danger")
        st.error(f"The verified local source or simulation could not be prepared. {exc}")
        return

    try:
        settings = parse_draft(state.draft, state.defaults)
        error = None
    except ValueError as exc:
        settings, error = None, str(exc)
    run = state.active
    stale = settings != run.settings or bool(state.run_error)
    if error:
        status, detail, tone = "Invalid inputs", error, "danger"
    elif state.run_error:
        status, detail, tone = "Run unavailable", state.run_error, "danger"
    elif stale:
        status, detail, tone = "Results stale", "Run comparison to refresh", "warning"
    elif run.winner is None:
        status, detail, tone = "No feasible candidate", f"Run {state.run_id:03} · Completed", "danger"
    else:
        status, detail, tone = "Simulation ready", f"Run {state.run_id:03} · Python engine", "success"
    with header.container():
        topbar(page, status, detail, tone)
    if stale:
        st.warning("Manager inputs differ from the active result, or the new run failed. "
                   "Displayed results are from the last completed run. Decisions and export are locked.")
    if page == "Overview":
        overview(run, stale)
    elif page == "Demand & Forecast":
        forecast(sales, run, calibration)
    elif page == "Policy Comparison":
        policies(run, stale)
    elif page == "What-if Lab":
        what_if(run, stale, error, calibration)
    elif page == "Decision Explanation":
        explanation(run, stale)
    else:
        validation(sales, run, stale)
