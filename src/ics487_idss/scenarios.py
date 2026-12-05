"""Seeded empirical residuals and exact integer operating-day allocation."""
from collections import Counter
from dataclasses import dataclass
from hashlib import sha256
import json

import numpy as np


@dataclass(frozen=True)
class Scenario:
    id: str
    demand: tuple[int, ...]
    weekly_totals: tuple[int, ...] = ()


@dataclass(frozen=True)
class ScenarioBank:
    paths: tuple[Scenario, ...]
    weekdays: tuple[int, ...]
    weekly_forecasts: tuple[float, ...]

    @property
    def digest(self):
        payload = [(path.id, path.demand) for path in self.paths]
        return sha256(json.dumps(payload, separators=(",", ":")).encode()).hexdigest()


def allocate(total: int, shares: tuple[float, ...]) -> tuple[int, ...]:
    """Use largest remainders, breaking equal fractions by weekday order."""
    exact = total * np.asarray(shares) / sum(shares)
    units = np.floor(exact).astype(int)
    remaining = total - int(units.sum())
    order = np.argsort(-(exact - units), kind="stable")
    units[order[:remaining]] += 1
    return tuple(map(int, units))


def generate(calibration, seed: int, count: int, weeks: int) -> ScenarioBank:
    if any(type(value) is not int for value in (seed, count, weeks)) or not (
        0 <= seed < 2**32 and 1 <= count <= 100 and 1 <= weeks <= 52
    ):
        raise ValueError("Use seed 0 to 4294967295, 1 to 100 scenarios and 1 to 52 weeks.")

    frequencies = Counter(calibration.weekday_patterns)
    weekdays = min(frequencies, key=lambda pattern: (-frequencies[pattern], pattern))
    patterns = [
        shares for pattern, shares in zip(calibration.weekday_patterns, calibration.share_patterns)
        if pattern == weekdays
    ]
    forecasts = tuple(map(float, calibration.fit.forecast(weeks)))
    rng = np.random.default_rng(seed)
    residuals = rng.choice(calibration.residuals.to_numpy(), size=(count, weeks))
    pattern_indices = rng.integers(len(patterns), size=(count, weeks))

    paths = []
    for index, (errors, indices) in enumerate(zip(residuals, pattern_indices), 1):
        totals = tuple(max(0, round(forecast + error)) for forecast, error in zip(forecasts, errors))
        days = tuple(day for total, i in zip(totals, indices) for day in allocate(total, patterns[i]))
        paths.append(Scenario(f"S{index:03d}", days, totals))
    return ScenarioBank(tuple(paths), weekdays, forecasts)
