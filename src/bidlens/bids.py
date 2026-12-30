"""Load bid rows into arrays, one table per pay item."""
import csv
from dataclasses import dataclass
from datetime import date
from pathlib import Path

import numpy as np

EPOCH = date(2015, 1, 1)


def to_years(day: str) -> float:
    return (date.fromisoformat(day) - EPOCH).days / 365.25


@dataclass
class Bids:
    """Bids for one item. `contract` holds integer ids into `contracts`."""

    item: str
    description: str
    unit: str
    log_qty: np.ndarray
    log_price: np.ndarray
    year: np.ndarray
    district: np.ndarray
    contract: np.ndarray
    contracts: list[str]
    day: np.ndarray
    rank: np.ndarray

    def __len__(self) -> int:
        return len(self.log_price)

    def where(self, mask: np.ndarray) -> "Bids":
        return Bids(self.item, self.description, self.unit, self.log_qty[mask], self.log_price[mask],
                    self.year[mask], self.district[mask], self.contract[mask], self.contracts,
                    self.day[mask], self.rank[mask])

    def weights(self) -> np.ndarray:
        """Each contract counts once, however many firms bid on it."""
        counts = np.bincount(self.contract, minlength=len(self.contracts))
        return 1.0 / counts[self.contract]


def from_rows(rows: list[dict]) -> Bids:
    """Build one table. Rows in a unit other than the most common one are left out, as are
    rows with no price or quantity, because neither can be compared."""
    if not rows:
        raise ValueError("no bids")
    units = [r["unit"] for r in rows]
    unit = max(set(units), key=units.count)
    seen, keep = set(), []
    for r in rows:
        key = (r["contract"], r["date"], r["bid_rank"], r["quantity"], r["price"])
        if r["unit"] == unit and float(r["price"]) > 0 and float(r["quantity"]) > 0 and key not in seen:
            seen.add(key)
            keep.append(r)
    keep.sort(key=lambda r: (r["date"], r["contract"], int(r["bid_rank"])))
    # The same contract number can be let again, so a letting is a number plus a date.
    names = [f"{r['contract']} {r['date']}" for r in keep]
    contracts = list(dict.fromkeys(names))
    index = {name: i for i, name in enumerate(contracts)}
    return Bids(
        keep[-1]["item"], keep[-1]["description"], unit,
        np.log([float(r["quantity"]) for r in keep]), np.log([float(r["price"]) for r in keep]),
        np.array([to_years(r["date"]) for r in keep]), np.array([int(r["district"]) for r in keep]),
        np.array([index[n] for n in names]), contracts,
        np.array([r["date"] for r in keep]), np.array([int(r["bid_rank"]) for r in keep]))


def read_csv(path: Path) -> list[dict]:
    with path.open(newline="") as f:
        return list(csv.DictReader(f))


def load_folder(folder: Path) -> dict[str, Bids]:
    grouped: dict[str, list[dict]] = {}
    for path in sorted(folder.glob("*.csv")):
        for row in read_csv(path):
            grouped.setdefault(row["item"], []).append(row)
    return {item: from_rows(rows) for item, rows in grouped.items()}
