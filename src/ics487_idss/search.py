"""Bounded paired policy search with an explicit service constraint."""
from dataclasses import dataclass, field
from fractions import Fraction
from itertools import product
from math import isfinite
from numbers import Real
from statistics import mean

from .inventory import Policy, simulate


@dataclass(frozen=True)
class Score:
    policy: Policy
    scenario_ids: tuple[str, ...]
    demand: int
    served: int
    unmet: int
    aggregate_fill: float | None
    scenario_miss: float | None
    stockout_day_fraction: float
    average_on_hand: float
    expected_orders: float
    ordering_cost: float
    holding_cost: float
    expected_cost: float
    cost_per_day: float
    feasible: bool
    objective_cost: Fraction = field(repr=False)


def grid(daily_mean, lead_time):
    """Cover batch, buffer and review sizes measured in development sales days."""
    def units(days):
        return max(1, round(daily_mean * days))

    buffers = (0.5, 2, 4, 7, 10)
    qr = {
        Policy("Q,r", units(batch), units(lead_time + buffer))
        for batch, buffer in product((2, 4, 7), buffers)
    }
    ts = {
        Policy("T,S", interval, units(interval + lead_time + buffer))
        for interval, buffer in product((1, 3, 5), buffers)
    }
    return tuple(sorted(qr | ts))


def score(policy, paths, assumptions, target):
    if isinstance(target, bool) or not isinstance(target, Real) or not 0 <= target <= 1:
        raise ValueError("Fill target must be between 0 and 1 inclusive.")
    try:
        runs = [simulate(path.demand, policy, assumptions) for path in paths]
    except OverflowError as exc:
        raise ValueError("Simulated costs exceed the supported numeric range. Reduce cost or inventory inputs.") from exc
    days = sum(run.days for run in runs)
    if days == 0:
        raise ValueError("At least one scenario operating day is required.")
    demand = sum(run.demand for run in runs)
    served = sum(run.served for run in runs)
    fill = served / demand if demand else None
    misses = [run.fill < target for run in runs if run.demand]
    orders = sum(run.orders for run in runs)
    stock_days = sum(run.on_hand_days for run in runs)
    # Interpret each manager-entered rate by its decimal text and rank exact costs.
    exact_order = Fraction(str(assumptions.ordering_cost)) * orders / len(runs)
    exact_holding = Fraction(str(assumptions.holding_cost)) * stock_days / len(runs)
    exact_total = exact_order + exact_holding
    try:
        order_cost = float(exact_order)
        holding_cost = float(exact_holding)
        total_cost = order_cost + holding_cost
        daily_cost = float(exact_total * len(runs) / days)
    except OverflowError as exc:
        raise ValueError("Simulated costs exceed the supported numeric range. Reduce cost or inventory inputs.") from exc
    if not all(isfinite(cost) for cost in (total_cost, daily_cost)):
        raise ValueError("Simulated costs exceed the supported numeric range. Reduce cost or inventory inputs.")
    return Score(
        policy=policy, scenario_ids=tuple(path.id for path in paths), demand=demand,
        served=served, unmet=demand - served, aggregate_fill=fill,
        scenario_miss=mean(misses) if misses else None,
        stockout_day_fraction=sum(run.stockout_days for run in runs) / days,
        average_on_hand=stock_days / days,
        expected_orders=orders / len(runs),
        ordering_cost=order_cost, holding_cost=holding_cost,
        expected_cost=total_cost,
        cost_per_day=daily_cost,
        feasible=fill is not None and fill >= target,
        objective_cost=exact_total,
    )


def cost_rank(row):
    """Break equal cost by lower scenario risk, lower stock, then policy tuple."""
    return row.objective_cost, row.scenario_miss, row.average_on_hand, row.policy


def service_rank(row):
    fill = row.aggregate_fill if row.aggregate_fill is not None else -1
    return -fill, row.objective_cost, row.policy


def compare(policies, bank, assumptions, target):
    rows = tuple(score(policy, bank.paths, assumptions, target) for policy in policies)
    winner = min((row for row in rows if row.feasible), key=cost_rank, default=None)
    return rows, winner


def family_leaders(rows):
    """Pick each family's least-cost feasible setting or best-service fallback."""
    leaders = []
    for family in sorted({row.policy.family for row in rows}):
        family_rows = [row for row in rows if row.policy.family == family]
        leaders.append(min((row for row in family_rows if row.feasible), key=cost_rank,
                           default=min(family_rows, key=service_rank)))
    return tuple(leaders)
