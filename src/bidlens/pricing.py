"""Price one item from past bids: a level that depends on quantity, district and date, plus a range.

Everything works on log prices, so errors are ratios. The range comes from how far real bids landed
from forecasts made before those bids were opened, not from how well the curve fits its own data.
"""
from dataclasses import asdict, dataclass

import numpy as np

from .bids import Bids

MIN_CONTRACTS = 40
HALF_LIFE = 2.0       # years; older bids count for less
DISTRICT_PULL = 4.0   # contracts' worth of pull towards the statewide price
LEVELS = {"range": 0.80, "limits": 0.95}


class NotEnoughBids(ValueError):
    pass


def weighted_quantile(values: np.ndarray, weights: np.ndarray, q: float) -> float:
    order = np.argsort(values)
    cumulative = np.cumsum(weights[order]) - 0.5 * weights[order]
    return float(np.interp(q * weights.sum(), cumulative, values[order]))


@dataclass
class Curve:
    """Fitted price level and spread for an item. Plain numbers, so it can be saved as JSON."""

    knots: list[float]
    level: list[float]          # intercept, slope, one bend per knot, yearly trend
    districts: dict[str, float]
    as_of: float
    spread: list[float]         # spread of log price: intercept and slope on log quantity

    def basis(self, log_qty, year):
        q = np.atleast_1d(np.asarray(log_qty, float))
        t = np.atleast_1d(np.asarray(year, float))
        columns = [np.ones_like(q), q - self.knots[1]]
        columns += [np.maximum(q - k, 0) for k in self.knots]
        # The trend stops at the last bid seen. It is not carried into the future.
        columns.append(np.minimum(t - self.as_of, 0) * np.ones_like(q))
        return np.column_stack(columns)

    def predict(self, log_qty, district, year) -> np.ndarray:
        shift = np.array([self.districts.get(str(int(d)), 0.0) for d in np.atleast_1d(district)])
        return self.basis(log_qty, year) @ np.array(self.level) + shift

    def scale(self, log_qty) -> np.ndarray:
        q = np.atleast_1d(np.asarray(log_qty, float)) - self.knots[1]
        return np.exp(np.clip(self.spread[0] + self.spread[1] * q, np.log(0.03), np.log(3.0)))


def fit_curve(bids: Bids) -> Curve:
    if len(np.unique(bids.contract)) < MIN_CONTRACTS:
        raise NotEnoughBids(f"{len(np.unique(bids.contract))} past contracts, need {MIN_CONTRACTS}")
    knots = [float(k) for k in np.quantile(bids.log_qty, [0.25, 0.5, 0.75])]
    as_of = float(bids.year.max())
    curve = Curve(knots, [], {}, as_of, [0.0, 0.0])
    names = sorted(set(bids.district.tolist()))
    x = np.hstack([curve.basis(bids.log_qty, bids.year),
                   (bids.district[:, None] == np.array(names)[None, :]).astype(float)])
    base = bids.weights() * 0.5 ** ((as_of - bids.year) / HALF_LIFE)
    n_level = x.shape[1] - len(names)
    penalty = np.diag([1e-6, 1e-3] + [1.0] * len(knots) + [1.0] + [DISTRICT_PULL] * len(names))
    weight = base.copy()
    for _ in range(12):  # Huber weights: a wild price pulls the curve less
        xw = x * weight[:, None]
        beta = np.linalg.solve(xw.T @ x + penalty, xw.T @ bids.log_price)
        gap = np.abs(bids.log_price - x @ beta)
        cut = 1.5 * 1.4826 * max(weighted_quantile(gap, base, 0.5), 1e-3)
        weight = base * np.minimum(1.0, cut / np.maximum(gap, 1e-9))
    curve.level = [float(b) for b in beta[:n_level]]
    curve.districts = {str(d): float(b) for d, b in zip(names, beta[n_level:])}
    q = bids.log_qty - knots[1]
    log_gap = np.log(np.maximum(gap, 0.02))
    mean_q, mean_g = np.average(q, weights=base), np.average(log_gap, weights=base)
    slope = np.average((q - mean_q) * (log_gap - mean_g), weights=base) / (np.average((q - mean_q) ** 2, weights=base) + 0.1)
    slope = float(np.clip(slope, -0.3, 0.1))
    curve.spread = [float(mean_g - slope * mean_q), slope]
    return curve


def rival_gaps(bids: Bids) -> tuple[np.ndarray, np.ndarray]:
    """Each bid's log gap to the median of the other bids on its contract, with 2 or more others.
    Returns the gaps and the number of other bids; rows without enough rivals are NaN."""
    gaps, others = np.full(len(bids), np.nan), np.zeros(len(bids), int)
    order = np.argsort(bids.contract, kind="stable")
    for rows in np.split(order, np.flatnonzero(np.diff(bids.contract[order])) + 1):
        others[rows] = len(rows) - 1
        if len(rows) >= 3:
            prices = bids.log_price[rows]
            for i, row in enumerate(rows):
                gaps[row] = prices[i] - np.median(np.delete(prices, i))
    return gaps, others


@dataclass
class PriceBook:
    """All that is needed to price one item. No single bid is stored in it."""

    item: str
    description: str
    unit: str
    curve: Curve
    bands: dict[str, list[float]]
    rival_limits: list[float]
    contracts: int
    bids: int
    first_day: str
    last_day: str
    qty_seen: list[float]
    qty_common: list[float]     # middle 96% of contracts, for drawing
    district_contracts: dict[str, int]

    def to_json(self) -> dict:
        return asdict(self)

    @staticmethod
    def from_json(raw: dict) -> "PriceBook":
        return PriceBook(**{**raw, "curve": Curve(**raw["curve"])})

    def log_band(self, log_qty, district, year, level: str = "range"):
        mid, scale = self.curve.predict(log_qty, district, year), self.curve.scale(log_qty)
        low, high = self.bands[level]
        return mid + low * scale, mid + self.bands["middle"][0] * scale, mid + high * scale


def build_book(bids: Bids, quarters: int = 6) -> PriceBook:
    """Fit on all bids given. Set the range from forecasts of the last quarters, each made
    using only bids opened before that quarter."""
    curve = fit_curve(bids)
    end = bids.year.max() + 1e-6
    scores, weights = [], []
    for k in range(quarters):
        start, stop = end - (k + 1) / 4, end - k / 4
        ahead = bids.where((bids.year >= start) & (bids.year < stop))
        if not len(ahead):
            continue
        try:
            past = fit_curve(bids.where(bids.year < start))
        except NotEnoughBids:
            break
        scores.append((ahead.log_price - past.predict(ahead.log_qty, ahead.district, ahead.year))
                      / past.scale(ahead.log_qty))
        weights.append(ahead.weights())
    if not scores:
        raise NotEnoughBids("too little history to check forecasts against")
    score, weight = np.concatenate(scores), np.concatenate(weights)
    room = 1 + 1 / weight.sum()  # small-sample allowance, one unit per contract
    bands = {"middle": [weighted_quantile(score, weight, 0.5)]}
    for name, share in LEVELS.items():
        tail = max(0.0, (1 - min(1.0, share * room)) / 2)
        bands[name] = [weighted_quantile(score, weight, tail), weighted_quantile(score, weight, 1 - tail)]
    recent = bids.where(bids.year > end - 3)
    gaps, _ = rival_gaps(recent)
    known = ~np.isnan(gaps)
    if known.sum() >= 40:
        w = recent.weights()[known]
        rivals = [weighted_quantile(gaps[known], w, 0.025), weighted_quantile(gaps[known], w, 0.975)]
    else:
        rivals = []
    per_district = {str(d): int(len(np.unique(bids.contract[bids.district == d]))) for d in sorted(set(bids.district.tolist()))}
    return PriceBook(bids.item, bids.description, bids.unit, curve, bands, rivals,
                     len(np.unique(bids.contract)), len(bids), str(bids.day[0]), str(bids.day[-1]),
                     [float(np.exp(bids.log_qty.min())), float(np.exp(bids.log_qty.max()))],
                     [float(np.exp(weighted_quantile(bids.log_qty, bids.weights(), q))) for q in (0.02, 0.98)],
                     per_district)
