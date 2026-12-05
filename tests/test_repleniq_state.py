import pytest
from types import SimpleNamespace

from src.ics487_idss import repleniq
from src.ics487_idss.repleniq_state import FIELDS, draft_values, parse_draft
from src.ics487_idss.run import read_defaults


def test_default_inputs_round_trip():
    defaults = read_defaults()
    assert parse_draft(draft_values(defaults), defaults) == defaults


@pytest.mark.parametrize("field", FIELDS)
def test_empty_fields_are_required(field):
    defaults = read_defaults()
    draft = draft_values(defaults) | {field: " "}
    with pytest.raises(ValueError, match="is required"):
        parse_draft(draft, defaults)


@pytest.mark.parametrize("field,value", [
    ("lead_time", "2.5"), ("lead_time", "31"), ("target", "-1"),
    ("ordering_cost", "nan"), ("holding_cost", "1e309"),
    ("initial_inventory", "-1"), ("scenario_count", "0"), ("seed", "4294967296"),
])
def test_invalid_draft(field, value):
    defaults = read_defaults()
    with pytest.raises(ValueError, match="must be a finite"):
        parse_draft(draft_values(defaults) | {field: value}, defaults)


def test_zero_is_distinct_from_empty():
    defaults = read_defaults()
    values = {"target": "0", "ordering_cost": "0", "holding_cost": "0", "initial_inventory": "0"}
    parsed = parse_draft(draft_values(defaults) | values, defaults)
    assert all(parsed[key] == 0 for key in values)


def test_callbacks_from_previous_preset_generation_are_ignored(monkeypatch):
    state = SimpleNamespace(draft_revision=2, draft={"initial_inventory": "0"})
    monkeypatch.setattr(repleniq.st, "session_state", state)
    repleniq.draft_change(1, "initial_inventory")
    repleniq.run_draft(None, 1)
    assert state.draft == {"initial_inventory": "0"}
