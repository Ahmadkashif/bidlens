"""Run the study, print it, and save the results and a few example lettings."""
import json
from pathlib import Path

import numpy as np

from .bids import load_folder, to_years
from .lens import read_price
from .pricing import build_book
from .study import METHODS, run, summarise


def examples(items, start: str, end: str) -> list[dict]:
    """The clearest letting of each kind in the test period: same rule for every item, no hand picking."""
    best: dict[str, tuple] = {}
    for item, bids in items.items():
        for quarter in np.arange(to_years(start), to_years(end), 0.25):
            mask = (bids.year >= quarter) & (bids.year < quarter + 0.25)
            if not mask.any():
                continue
            try:
                book = build_book(bids.where(bids.year < quarter))
            except ValueError:
                continue
            for c in np.unique(bids.contract[mask]):
                job = bids.where(bids.contract == c)
                if not 5 <= len(job) <= 9:
                    continue
                prices = np.exp(job.log_price).round(2).tolist()
                qty, district, year = float(np.exp(job.log_qty[0])), int(job.district[0]), float(job.year[0])
                reads = [read_price(book, p, qty, district, year, prices[:i] + prices[i + 1:]) for i, p in enumerate(prices)]
                verdicts = [r.verdict for r in reads]
                gaps = np.abs(np.log(prices) - np.log(reads[0].middle))
                if verdicts.count("bidder alone") == 1 and verdicts.count("in line") == len(prices) - 1:
                    kind, strength = "bidder alone", float(gaps.max())
                elif verdicts.count("job is unusual") == len(prices):
                    kind, strength = "job is unusual", float(gaps.min())
                elif set(verdicts) == {"in line"}:
                    kind, strength = "in line", len(prices) - float(gaps.max())
                else:
                    continue
                if kind not in best or strength > best[kind][0]:
                    r = reads[0]
                    best[kind] = (strength, {
                        "kind": kind, "item": item, "description": bids.description, "unit": bids.unit,
                        "contract": bids.contracts[c].split()[0], "date": str(job.day[0]), "district": district,
                        "quantity": round(qty, 2), "prices": prices, "verdicts": verdicts,
                        **{k: round(getattr(r, k), 2) for k in ("floor", "low", "middle", "high", "ceiling")}})
    return [best[k][1] for k in ("in line", "bidder alone", "job is unusual") if k in best]


def do_study(args) -> int:
    items = load_folder(Path(args.data))
    result = summarise(run(items, args.start, args.end))
    print(f"{'':<14}{'in range':>10}{'high/low':>10}{'score':>8}{'typical miss':>14}{'flagged':>9}")
    for method in METHODS:
        s = result["overall"][method]
        print(f"{method:<14}{s['coverage']:>10.1%}{s['width']:>10.2f}{s['interval_score']:>8.3f}"
              f"{s['typical_error']:>14.1%}{s['outside_limits']:>9.1%}")
    s = result["overall"]["bidlens"]
    print(f"{s['contracts']} item prices to forecast, {s['bids']} bids, {len(result['items'])} items\n")
    for item, scores in result["items"].items():
        print(item, *(f"{m}: {v['coverage']:.0%} x{v['width']:.2f} {v['interval_score']:.2f} {v['typical_error']:.0%}" for m, v in scores.items()),
              scores["bidlens"]["contracts"], sep="  ")
    print()
    for name, row in result["slips"].items():
        print(f"{name:<20}", *(f"{m} {v:.1%}" for m, v in row.items()), sep="  ")
    print(result["verdicts"])
    if args.save:
        newest = max(str(b.day[-1]) for b in items.values())
        result = {"test_period": [args.start, min(args.end, newest)], "newest_bid": newest,
                  "rows_loaded": sum(len(b) for b in items.values()), **result}
        rounded = json.loads(json.dumps(result), parse_float=lambda x: round(float(x), 4))
        Path("study/results.json").write_text(json.dumps(rounded, indent=1) + "\n")
        Path("examples/lettings.json").write_text(json.dumps(examples(items, args.start, args.end), indent=1) + "\n")
    return 0
