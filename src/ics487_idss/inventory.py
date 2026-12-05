"""Deterministic operating-day lost-sales inventory simulation."""
from dataclasses import dataclass
from math import isfinite
from numbers import Integral, Real


@dataclass(frozen=True, order=True)
class Policy:
    family: str
    interval_or_quantity: int
    level: int

    def __post_init__(self):
        if self.family not in {"Q,r", "T,S"}:
            raise ValueError("Policy must be Q,r or T,S.")
        if (
            type(self.interval_or_quantity) is not int or self.interval_or_quantity < 1
            or type(self.level) is not int or self.level < 0
        ):
            raise ValueError("Q or T must be a positive integer and r or S a nonnegative integer.")

    @property
    def label(self):
        first, second = ("Q", "r") if self.family == "Q,r" else ("T", "S")
        return f"({self.family}) {first}={self.interval_or_quantity}, {second}={self.level}"

    def order(self, day, position):
        if self.family == "Q,r":
            return self.interval_or_quantity if position <= self.level else 0
        if (day + 1) % self.interval_or_quantity == 0:
            return max(0, self.level - position)
        return 0


@dataclass(frozen=True)
class Assumptions:
    lead_time: int
    ordering_cost: float
    holding_cost: float
    initial_inventory: int
    initial_arrivals: tuple[tuple[int, int], ...] = ()

    def __post_init__(self):
        if type(self.lead_time) is not int or self.lead_time < 1:
            raise ValueError("Lead time must be at least one operating day.")
        if type(self.initial_inventory) is not int or self.initial_inventory < 0:
            raise ValueError("Starting inventory must be a nonnegative integer.")
        for cost in (self.ordering_cost, self.holding_cost):
            try:
                valid = isinstance(cost, Real) and not isinstance(cost, bool) and isfinite(cost) and cost >= 0
            except OverflowError:
                valid = False
            if not valid:
                raise ValueError("Ordering and holding costs must be finite, nonnegative numbers.")
        for due, units in self.initial_arrivals:
            if type(due) is not int or due < 0 or type(units) is not int or units <= 0:
                raise ValueError("Opening deliveries need a nonnegative due-day index and positive integer units.")


@dataclass(frozen=True)
class Day:
    operating_day: int
    received: int
    demand: int
    served: int
    lost: int
    end_on_hand: int
    position_before_order: int
    order: int
    due_day: int | None
    end_on_order: int


@dataclass(frozen=True)
class Simulation:
    days: int
    demand: int
    served: int
    stockout_days: int
    on_hand_days: int
    orders: int
    ordered_units: int
    received: int
    end_on_hand: int
    end_on_order: int
    ordering_cost: float
    holding_cost: float
    trace: tuple[Day, ...]

    @property
    def fill(self):
        return self.served / self.demand if self.demand else None


def simulate(demand, policy: Policy, assumptions: Assumptions, *, trace=False) -> Simulation:
    """Receive, serve, charge holding, then review. Day indices start at zero."""
    on_hand = assumptions.initial_inventory
    due = {}
    for day, units in assumptions.initial_arrivals:
        due[day] = due.get(day, 0) + units
    on_order = sum(due.values())
    total = served = stockouts = holding_units = orders = ordered = received = days = 0
    rows = []
    for day, need in enumerate(demand):
        if not isinstance(need, Integral) or isinstance(need, bool) or need < 0:
            raise ValueError("Demand must contain nonnegative integer units.")
        need = int(need)
        days += 1
        arrived = due.pop(day, 0)
        received += arrived
        on_order -= arrived
        on_hand += arrived

        sold = min(on_hand, need)
        on_hand -= sold
        lost = need - sold
        total += need
        served += sold
        stockouts += int(lost > 0)
        holding_units += on_hand

        position = on_hand + on_order
        order = policy.order(day, position)
        arrival = None
        if order:
            arrival = day + assumptions.lead_time
            due[arrival] = due.get(arrival, 0) + order
            on_order += order
            orders += 1
            ordered += order
        if trace:
            rows.append(Day(day + 1, arrived, need, sold, lost, on_hand, position, order,
                            arrival + 1 if arrival is not None else None, on_order))

    return Simulation(
        days, total, served, stockouts, holding_units, orders, ordered, received,
        on_hand, on_order, orders * assumptions.ordering_cost,
        holding_units * assumptions.holding_cost, tuple(rows),
    )
