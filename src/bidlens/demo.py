"""Write one self-contained page from the shipped price book, example lettings and study results."""
import json
from importlib import resources
from pathlib import Path

import numpy as np

from .cli import money
from .pricing import PriceBook


def tidy(name: str) -> str:
    text = name.capitalize()
    for word in ("Class 2", "Type a", "Type b", "Type k"):
        text = text.replace(word.lower(), word.title() if word.startswith("Type") else word)
    return text.replace("(type", "(Type")


def grid(book: PriceBook) -> list[list[float]]:
    """Log quantity, then the five log price lines, for a district with no shift."""
    low, high = np.log(book.qty_common)
    q = np.unique(np.concatenate([np.linspace(low, high, 28), book.curve.knots]))
    none = np.zeros(len(q), int)  # no district 0 exists, so no shift is added
    now = np.full(len(q), book.curve.as_of)
    lo, mid, hi = book.log_band(q, none, now)
    floor, _, ceiling = book.log_band(q, none, now, "limits")
    return np.column_stack([q, floor, lo, mid, hi, ceiling]).round(4).tolist()


def build_page(books: dict[str, PriceBook], jobs: list[dict], results: dict) -> str:
    data = {
        "books": {k: {"name": tidy(b.description), "unit": b.unit, "grid": grid(b),
                      "districts": {d: round(v, 4) for d, v in b.curve.districts.items()}}
                  for k, b in books.items()},
        "jobs": [{**j, "name": tidy(j["description"])} for j in jobs],
        "results": {k: results[k] for k in ("overall", "verdicts", "test_period")},
        "first": min(b.first_day for b in books.values()), "last": max(b.last_day for b in books.values())}
    text = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    return (resources.files("bidlens") / "page.html").read_text().replace("__DATA__", text)


def run_demo(books: dict[str, PriceBook]) -> int:
    jobs = json.loads(Path("examples/lettings.json").read_text())
    results = json.loads(Path("study/results.json").read_text())
    for j in jobs:
        print(f"{j['contract']} {j['date']}  {tidy(j['description'])}, {j['quantity']:,.0f} {j['unit']}")
        print(f"  expected {money(j['low'])} to {money(j['high'])}: {j['kind']}")
        print("  " + "  ".join(money(p) + ("" if v == "in line" else " (!)") for p, v in zip(j["prices"], j["verdicts"])))
    ours, tips = results["overall"]["bidlens"], results["overall"]["search tips"]
    print(f"\nOn {ours['contracts']:,} later item prices, {ours['coverage']:.0%} of bids fell in the 80% range (search tips {tips['coverage']:.0%}).")
    print(f"The usual range was {ours['width']:.1f} times wide from low to high (search tips {tips['width']:.1f}).")
    out = Path("demo/index.html")
    out.parent.mkdir(exist_ok=True)
    out.write_text(build_page(books, jobs, results))
    print(f"Wrote {out}")
    return 0
