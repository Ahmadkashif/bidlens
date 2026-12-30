"""Command line entry point."""
import argparse
import csv
import json
import sys
from dataclasses import asdict
from datetime import date
from importlib import resources
from pathlib import Path

from .bids import load_folder, to_years
from .lens import read_price
from .pricing import NotEnoughBids, PriceBook, build_book

BOOK = "pricebook.json"


def load_books(path: str | None) -> dict[str, PriceBook]:
    text = Path(path).read_text() if path else (resources.files("bidlens") / BOOK).read_text()
    return {item: PriceBook.from_json(raw) for item, raw in json.loads(text).items()}


def money(value: float) -> str:
    return f"${value:,.2f}" if value < 1000 else f"${value:,.0f}"


def pick(books: dict[str, PriceBook], item: str) -> PriceBook:
    if item not in books:
        raise ValueError(f"item {item} is not in the price book; run 'bidlens items' for the list")
    return books[item]


def show(book: PriceBook, reading, with_price: bool) -> None:
    print(f"{book.item} {book.description}, per {book.unit}")
    print(f"  Range        {money(reading.low)} to {money(reading.high)}   (middle {money(reading.middle)})")
    print(f"  Flag limits  {money(reading.floor)} and {money(reading.ceiling)}")
    if with_price:
        print(f"  Your price   {money(reading.price)}   {reading.verdict}")
        if reading.rival_median is not None:
            print(f"  Rivals       {money(reading.rival_median)} in the middle")
        print(f"  {reading.why}")
    print(f"  Based on {book.contracts:,} contracts, {book.first_day} to {book.last_day}")
    for note in reading.warnings:
        print(f"  Note: {note}")


def do_items(args, books) -> int:
    for book in books.values():
        print(f"{book.item}  {book.unit:<5} {book.contracts:>5} contracts  {book.description}")
    return 0


def do_price(args, books) -> int:
    book = pick(books, args.item)
    year = to_years(args.date)
    checking = args.command == "check"
    middle = float(read_price(book, 1.0, args.qty, args.district, year).middle)
    rivals = [float(r) for r in args.rivals.split(",")] if checking and args.rivals else []
    reading = read_price(book, args.price if checking else middle, args.qty, args.district, year, rivals)
    if args.json:
        print(json.dumps(asdict(reading), indent=1))
    else:
        show(book, reading, checking)
    return int(checking and reading.verdict != "in line")


def do_sheet(args, books) -> int:
    """Check a bid schedule: a CSV with item, quantity and price columns."""
    year, out = to_years(args.date), []
    with open(args.file, newline="") as f:
        for line, row in enumerate(csv.DictReader(f), 2):
            try:
                item, qty, price = row["item"].strip(), float(row["quantity"]), float(row["price"])
            except (KeyError, TypeError, ValueError, AttributeError) as error:
                raise ValueError(f"line {line}: need item, quantity and price") from error
            if item not in books:
                out.append({"item": item, "quantity": qty, "price": price, "verdict": "not covered"})
                continue
            r = read_price(books[item], price, qty, args.district, year)
            out.append({"item": item, "quantity": qty, "price": price, "verdict": r.verdict, "low": r.low, "high": r.high})
    if args.json:
        print(json.dumps(out, indent=1))
    else:
        for r in out:
            span = f"{money(r['low'])} to {money(r['high'])}" if "low" in r else ""
            print(f"{r['item']:<8}{r['quantity']:>12,.0f}{money(r['price']):>14}  {r['verdict']:<13}{span}")
    return int(any(r["verdict"] == "out of line" for r in out))


def do_build(args) -> int:
    books = {}
    for item, bids in load_folder(Path(args.data)).items():
        try:
            books[item] = build_book(bids).to_json()
        except NotEnoughBids as error:
            print(f"{item} left out: {error}", file=sys.stderr)
    rounded = json.loads(json.dumps(books), parse_float=lambda x: float(f"{float(x):.6g}"))
    Path(args.out).write_text(json.dumps(rounded, indent=1) + "\n")
    print(f"{len(books)} items written to {args.out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="bidlens", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    today = date.today().isoformat()
    for name, text in {"items": "list the pay items covered", "price": "give a range for an item",
                       "check": "judge one unit price", "sheet": "check a bid schedule (CSV)"}.items():
        sub = commands.add_parser(name, help=text)
        sub.add_argument("--book", help="price book to use instead of the one shipped")
        if name == "items":
            continue
        if name == "sheet":
            sub.add_argument("file")
        else:
            sub.add_argument("item")
            sub.add_argument("--qty", type=float, required=True)
        if name == "check":
            sub.add_argument("--price", type=float, required=True)
            sub.add_argument("--rivals", help="other bidders' unit prices, separated by commas")
        sub.add_argument("--district", type=int, required=True, choices=range(1, 13), metavar="1-12")
        sub.add_argument("--date", default=today)
        sub.add_argument("--json", action="store_true")
    build = commands.add_parser("build", help="fit the price book from downloaded bids")
    build.add_argument("--data", default="data/bids")
    build.add_argument("--out", default="src/bidlens/" + BOOK)
    study = commands.add_parser("study", help="test the ranges on later contracts")
    study.add_argument("--data", default="data/bids")
    study.add_argument("--start", default="2025-01-01")
    study.add_argument("--end", default="2027-01-01")
    study.add_argument("--save", action="store_true", help="write study/results.json and examples/lettings.json")
    commands.add_parser("demo", help="write demo/index.html, offline")
    args = parser.parse_args(argv)
    try:
        if args.command == "build":
            return do_build(args)
        if args.command == "study":
            from .report import do_study
            return do_study(args)
        if args.command == "demo":
            from .demo import run_demo
            return run_demo(load_books(None))
        books = load_books(args.book)
        return {"items": do_items, "price": do_price, "check": do_price, "sheet": do_sheet}[args.command](args, books)
    except (ValueError, OSError) as error:
        print(f"bidlens: {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
