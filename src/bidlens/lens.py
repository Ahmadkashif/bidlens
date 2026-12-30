"""Judge a unit price against history and, once bids are open, against the rival bids."""
import math
from dataclasses import dataclass
from statistics import median

from .pricing import PriceBook

VERDICTS = {
    "in line": "Inside what this item normally costs for this quantity and district.",
    "job is unusual": "Outside the normal range, but the rival bids moved with it. Look for a reason in the job.",
    "bidder alone": "Outside the normal range and away from the rival bids. Check for a slip or an unbalanced bid.",
    "away from rivals": "Normal for this item, but the rivals on this job priced it very differently.",
    "out of line": "Outside the normal range. The rival bids are too few, or too mixed, to say why.",
}


@dataclass
class Reading:
    verdict: str
    price: float
    low: float
    middle: float
    high: float
    floor: float
    ceiling: float
    rival_median: float | None
    warnings: list[str]

    @property
    def why(self) -> str:
        return VERDICTS[self.verdict]


def cautions(book: PriceBook, qty: float, district: int, year: float) -> list[str]:
    notes = []
    low, high = book.qty_seen
    if not low <= qty <= high:
        notes.append(f"Quantity {qty:g} is outside the {low:g} to {high:g} {book.unit} seen before.")
    seen = book.district_contracts.get(str(district), 0)
    if seen < 5:
        notes.append(f"Only {seen} past contracts in district {district:02d}. The price is mostly statewide.")
    if year - book.curve.as_of > 0.5:
        notes.append(f"The newest bid used is from {book.last_day}. Prices may have moved since.")
    return notes


def judge(past: bool, alone: bool | None, moved: bool) -> str:
    """past: outside the limits from history. alone: outside the rival limits, None if unknown.
    moved: the middle rival is outside the normal range on the same side as this price."""
    if past:
        return "bidder alone" if alone else "job is unusual" if moved else "out of line"
    return "away from rivals" if alone else "in line"


def read_price(book: PriceBook, price: float, qty: float, district: int, year: float,
               rivals: list[float] = ()) -> Reading:
    if not (price > 0 and qty > 0 and math.isfinite(price) and math.isfinite(qty)):
        raise ValueError("price and quantity must be above zero")
    if any(not r > 0 for r in rivals):
        raise ValueError("rival prices must be above zero")
    log_qty, log_price = math.log(qty), math.log(price)
    low, middle, high = (float(v[0]) for v in book.log_band(log_qty, district, year))
    floor, _, ceiling = (float(v[0]) for v in book.log_band(log_qty, district, year, "limits"))
    alone, moved, rival_median = None, False, None
    if len(rivals) >= 2 and book.rival_limits:
        rival_median = median(rivals)
        rival_middle = median(math.log(r) for r in rivals)
        gap = log_price - rival_middle
        moved = rival_middle < low if log_price < low else rival_middle > high
        alone = not book.rival_limits[0] <= gap <= book.rival_limits[1]
    verdict = judge(not floor <= log_price <= ceiling, alone, moved)
    return Reading(verdict, price, *(math.exp(v) for v in (low, middle, high, floor, ceiling)),
                   rival_median, cautions(book, qty, district, year))
