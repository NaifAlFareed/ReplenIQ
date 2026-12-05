import pytest
from fractions import Fraction

from src.ics487_idss.inventory import Assumptions, Policy
from src.ics487_idss.scenarios import Scenario, ScenarioBank
from src.ics487_idss.search import compare, score


def bank(*paths):
    return ScenarioBank(tuple(Scenario(str(i), path) for i, path in enumerate(paths)), (0,), ())


def test_paired_minimum_cost_deterministic_tie_and_infeasible():
    candidates = (Policy("T,S", 1, 2), Policy("Q,r", 2, 0), Policy("Q,r", 2, 4))
    scenarios = bank((2, 1, 2), (1, 2, 3))
    assumed = Assumptions(1, 1, 1, 2)
    rows, winner = compare(candidates, scenarios, assumed, 0.8)
    assert {row.scenario_ids for row in rows} == {("0", "1")}
    assert winner.expected_cost == min(row.expected_cost for row in rows if row.feasible)
    assert winner == compare(tuple(reversed(candidates)), scenarios, assumed, 0.8)[1]
    rows, winner = compare(candidates, scenarios, Assumptions(1, 1, 1, 0), 1)
    assert winner is None and not any(row.feasible for row in rows)

    exact_tie = (Policy("T,S", 5, 0), Policy("Q,r", 1, 0))
    _, winner = compare(exact_tie, bank((1,)), Assumptions(2, 0, 0, 2), 1)
    assert winner.policy == exact_tie[1]


def test_weighted_fill_scenario_miss_and_zero_demand():
    policy = Policy("T,S", 4, 0)
    assumptions = Assumptions(1, 0, 1, 5)
    row = score(policy, bank((5,), (15,), (0,)).paths, assumptions, .75)
    assert (row.demand, row.served, row.unmet) == (20, 10, 10)
    assert row.aggregate_fill == .5
    assert row.scenario_miss == .5
    assert row.stockout_day_fraction == pytest.approx(1 / 3)
    row = score(policy, bank((5,), (5,), (20,)).paths, assumptions, .75)
    assert row.aggregate_fill == .5
    assert row.scenario_miss == pytest.approx(1 / 3)
    zero = score(policy, bank((0,)).paths, assumptions, 0)
    assert zero.aggregate_fill is None and zero.scenario_miss is None and not zero.feasible
    with pytest.raises(ValueError, match="target"):
        score(policy, bank((0,)).paths, assumptions, 1.01)


def test_exact_cost_tie_and_genuinely_distinct_close_costs():
    qr = Policy("Q,r", 1, 2)
    ts = Policy("T,S", 2, 3)
    scenarios = bank((0, 1, 2, 2, 1))
    rows, winner = compare((ts, qr), scenarios, Assumptions(1, 0.1, 0.3, 2), 0.5)
    assert rows[0].objective_cost == rows[1].objective_cost == Fraction(2)
    assert rows[1].average_on_hand < rows[0].average_on_hand
    assert winner.policy == qr
    rows, winner = compare((qr, ts), scenarios, Assumptions(1, 0.10000000000000002, 0.3, 2), 0.5)
    assert 0 < rows[0].objective_cost - rows[1].objective_cost < Fraction(1, 10**15)
    assert winner.policy == ts


@pytest.mark.parametrize("ordering,holding,opening", [(0, 1e308, 10), (1e308, 1e308, 1)])
def test_aggregate_cost_overflow_is_rejected(ordering, holding, opening):
    with pytest.raises(ValueError, match="costs exceed the supported numeric range"):
        compare((Policy("Q,r", 1, opening),), bank((0, 0)), Assumptions(1, ordering, holding, opening), 0)


@pytest.mark.parametrize("invalid", [True, "1", float("nan"), float("inf"), 10**400])
def test_invalid_cost_and_target_rejected(invalid):
    with pytest.raises(ValueError, match="costs must be"):
        Assumptions(1, invalid, 0, 2)
    with pytest.raises(ValueError, match="Fill target"):
        compare((Policy("Q,r", 1, 0),), bank((1,)), Assumptions(1, 0, 0, 2), invalid)


@pytest.mark.parametrize("cost", [0.0, 1e-12])
def test_zero_or_near_zero_cost_never_relaxes_fill_target(cost):
    candidates = (Policy("T,S", 1, 0), Policy("Q,r", 2, 0))
    scenarios = bank((2, 2, 2))
    rows, winner = compare(candidates, scenarios, Assumptions(1, cost, cost, 2), 1)
    assert not rows[0].feasible and rows[0].objective_cost <= winner.objective_cost
    assert winner.policy == candidates[1] and winner.aggregate_fill == 1.0
    _, winner = compare(candidates, scenarios, Assumptions(1, cost, cost, 0), 1)
    assert winner is None
