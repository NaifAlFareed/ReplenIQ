import pytest

from src.ics487_idss.inventory import Assumptions, Policy, simulate


def test_qr_trace_receipts_lost_sales_and_conservation():
    result = simulate([4, 10, 2, 8, 1], Policy("Q,r", 6, 6), Assumptions(2, 3, 0.5, 7), trace=True)
    assert [d.received for d in result.trace] == [0, 0, 6, 6, 0]
    assert [d.served for d in result.trace] == [4, 3, 2, 8, 1]
    assert [d.lost for d in result.trace] == [0, 7, 0, 0, 0]
    assert [d.order for d in result.trace] == [6, 6, 0, 6, 0]
    assert [d.end_on_order for d in result.trace] == [6, 12, 6, 6, 6]
    assert [d.due_day for d in result.trace] == [3, 4, None, 6, None]
    assert [d.end_on_hand for d in result.trace] == [3, 0, 4, 2, 1]
    assert result.end_on_hand == 7 + result.received - result.served
    assert result.end_on_order == result.ordered_units - result.received
    assert result.ordering_cost == 9
    assert result.holding_cost == 5


def test_ts_trace_review_days_and_opening_deliveries():
    result = simulate([5, 1, 8, 0, 1], Policy("T,S", 2, 8), Assumptions(1, 2, 1, 2, ((1, 3),)), trace=True)
    assert [d.received for d in result.trace] == [0, 3, 6, 0, 8]
    assert [d.position_before_order for d in result.trace] == [3, 2, 0, 0, 7]
    assert [d.order for d in result.trace] == [0, 6, 0, 8, 0]
    assert [d.end_on_hand for d in result.trace] == [0, 2, 0, 0, 7]
    assert result.stockout_days == 1
    assert result.received + result.end_on_order == result.ordered_units + 3
    assert result.ordering_cost == 4 and result.holding_cost == 9


def test_position_includes_outstanding_and_no_demand():
    settings = Assumptions(2, 2, .50, 0, ((2, 9),))
    result = simulate([0, 0, 0], Policy("Q,r", 4, 8), settings, trace=True)
    assert result.fill is None
    assert result.orders == 0 and result.end_on_hand == 9
    assert result.holding_cost == 4.5


@pytest.mark.parametrize("args", [(0, 0, 0, 0), (2, -1, 0, 0), (2, 0, float("nan"), 0), (2, 0, 0, -1)])
def test_bad_assumptions(args):
    with pytest.raises(ValueError):
        Assumptions(*args)


def test_invalid_policy_and_demand():
    with pytest.raises(ValueError):
        Policy("T,S", 0, 10)
    with pytest.raises(ValueError):
        simulate([-1], Policy("Q,r", 5, 1), Assumptions(1, 0, 0, 2))
