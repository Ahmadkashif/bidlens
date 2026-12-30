"""Measure the ranges on contracts opened after the bids they were built from.

Every quarter in the test years is priced using only earlier bids. Two simpler methods get the same
bids: the site's own search tips (same district, last three years, similar quantity) and the item's
statewide prices over three years.
"""
from concurrent.futures import ProcessPoolExecutor

import numpy as np

from .bids import Bids, to_years
from .pricing import NotEnoughBids, build_book, rival_gaps, weighted_quantile

METHODS = ["bidlens", "search tips", "statewide"]
SLIPS = {"ten times too high": 10.0, "double": 2.0, "half": 0.5, "ten times too low": 0.1}
QUANTILES = {"range": (0.1, 0.9), "limits": (0.025, 0.975)}


def lookup(past: Bids, log_qty: float, district: int, now: float, tips: bool) -> list[float]:
    """Percentiles of raw past prices: low limit, low, middle, high, high limit."""
    recent = past.year > now - 3
    masks = [recent]
    if tips:
        near = np.abs(past.log_qty - log_qty) <= np.log(10)
        masks = [recent & near & (past.district == district), recent & near, recent]
    chosen = next((m for m in masks if m.sum() >= 20), masks[-1])
    return [float(v) for v in np.quantile(past.log_price[chosen], [0.025, 0.1, 0.5, 0.9, 0.975])]


def run_item(args: tuple[Bids, float, float]) -> dict | None:
    """Forecast one item over the test period. Returns arrays, one row per held-out bid."""
    bids, start, stop = args
    gaps, _ = rival_gaps(bids)
    parts = []
    for quarter in np.arange(start, stop, 0.25):
        mask = (bids.year >= quarter) & (bids.year < min(quarter + 0.25, stop))
        past = bids.where(bids.year < quarter)
        if not mask.any():
            continue
        try:
            book = build_book(past)
        except NotEnoughBids:
            continue
        new = bids.where(mask)
        low, mid, high = book.log_band(new.log_qty, new.district, new.year)
        floor, _, ceiling = book.log_band(new.log_qty, new.district, new.year, "limits")
        bands = {"bidlens": np.column_stack([floor, low, mid, high, ceiling])}
        cache = {}
        for name in METHODS[1:]:
            rows = []
            for q, d in zip(new.log_qty, new.district):
                key = (name, float(q), int(d))
                if key not in cache:
                    cache[key] = lookup(past, q, d, quarter, name == "search tips")
                rows.append(cache[key])
            bands[name] = np.array(rows)
        limits = book.rival_limits or [-np.inf, np.inf]
        parts.append({"price": new.log_price, "contract": new.contract, "weight": new.weights(),
                      "gap": gaps[mask], "rival_low": np.full(len(new), limits[0]),
                      "rival_high": np.full(len(new), limits[1]), **bands})
    if not parts:
        return None
    return {k: np.concatenate([p[k] for p in parts]) for k in parts[0]}


def run(items: dict[str, Bids], first_day: str, end_day: str, workers: int = 4) -> dict[str, dict]:
    jobs = [(b, to_years(first_day), to_years(end_day)) for b in items.values()]
    with ProcessPoolExecutor(workers) as pool:
        found = list(pool.map(run_item, jobs))
    return {name: rows for name, rows in zip(items, found) if rows}


def score(rows: dict, method: str) -> dict:
    y, w, band = rows["price"], rows["weight"], rows[method]
    low, mid, high = band[:, 1], band[:, 2], band[:, 3]
    inside = (y >= low) & (y <= high)
    miss = np.maximum(low - y, 0) + np.maximum(y - high, 0)
    first = np.unique(rows["contract"], return_index=True)[1]
    typical = np.array([np.median(y[rows["contract"] == rows["contract"][i]]) for i in first])
    off = np.exp(np.abs(mid[first] - typical)) - 1
    return {"coverage": float(np.average(inside, weights=w)),
            "width": float(np.exp(weighted_quantile(high - low, w, 0.5))),
            "interval_score": float(np.average((high - low) + 10 * miss, weights=w)),
            "typical_error": float(np.median(off)),
            "outside_limits": float(np.average((y < band[:, 0]) | (y > band[:, 4]), weights=w)),
            "contracts": len(first), "bids": len(y)}


def flags(rows: dict, method: str, shift: float = 0.0, with_rivals: bool = False) -> np.ndarray:
    y = rows["price"] + shift
    out = (y < rows[method][:, 0]) | (y > rows[method][:, 4])
    if with_rivals:
        gap = rows["gap"] + shift
        out = out | (gap < rows["rival_low"]) | (gap > rows["rival_high"])
    return out


def pool(results: dict[str, dict]) -> dict:
    """Join items. Contract ids are made distinct across items."""
    joined, offset = {}, 0
    for rows in results.values():
        shifted = {**rows, "contract": rows["contract"] + offset}
        offset = int(shifted["contract"].max()) + 1
        for key, value in shifted.items():
            joined.setdefault(key, []).append(value)
    return {k: np.concatenate(v) for k, v in joined.items()}


def summarise(results: dict[str, dict]) -> dict:
    everything = pool(results)
    per_item = {item: {m: score(rows, m) for m in METHODS} for item, rows in results.items()}
    w = everything["weight"]
    share = lambda mask, where=slice(None): float(np.average(mask[where], weights=w[where]))
    with_rivals = ~np.isnan(everything["gap"])
    slips = {}
    for name, factor in {"none (real bids)": 1.0, **SLIPS}.items():
        s = float(np.log(factor))
        slips[name] = {m: share(flags(everything, m, s), with_rivals) for m in METHODS}
        slips[name]["bidlens and rivals"] = share(flags(everything, "bidlens", s, True), with_rivals)
    out = flags(everything, "bidlens") & with_rivals
    gap = everything["gap"]
    echoed = (gap >= everything["rival_low"]) & (gap <= everything["rival_high"])
    band, y = everything["bidlens"], everything["price"]
    moved = np.where(y < band[:, 0], y - gap < band[:, 1], y - gap > band[:, 3])
    return {"overall": {m: score(everything, m) for m in METHODS}, "items": per_item, "slips": slips,
            "verdicts": {"out_of_line_bids": int(out.sum()), "job_is_unusual": int((out & echoed & moved).sum()), "unclear": int((out & echoed & ~moved).sum()),
                         "bidder_alone": int((out & ~echoed).sum()),
                         "away_from_rivals": int((~out & with_rivals & ~echoed).sum()),
                         "bids_with_rivals": int(with_rivals.sum())}}
