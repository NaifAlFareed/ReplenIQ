"""Text entry and run identity for the ReplenIQ Streamlit frontend."""
from math import isfinite

FIELDS = {
    "lead_time": ("Lead time", "operating days", int, 1, 30),
    "initial_inventory": ("Starting inventory", "units", int, 0, None),
    "target": ("Target fill rate", "%", float, 0, 100),
    "ordering_cost": ("Ordering cost", "cost units/order", float, 0, None),
    "holding_cost": ("Holding cost", "cost units/unit/day", float, 0, None),
    "seed": ("Random seed", "", int, 0, 2**32 - 1),
    "scenario_count": ("Demand scenarios", "paths", int, 1, 100),
}


def draft_values(settings):
    return {
        key: str(round(settings[key] * 100, 10) if key == "target" else settings[key])
        for key in FIELDS
    }


def parse_draft(draft, defaults):
    settings = dict(defaults)
    for key, (label, _, convert, lower, upper) in FIELDS.items():
        raw = draft[key].strip()
        if not raw:
            raise ValueError(f"{label} is required.")
        try:
            value = convert(raw)
            in_range = isfinite(value) and value >= lower and (upper is None or value <= upper)
        except (ValueError, OverflowError):
            in_range = False
        if not in_range:
            bounds = f"{lower} to {upper}" if upper is not None else f"{lower} or higher"
            kind = "whole number" if convert is int else "number"
            raise ValueError(f"{label} must be a finite {kind} from {bounds}.")
        settings[key] = value / 100 if key == "target" else value
    return settings
