"""Download bid prices for a short list of pay items from the Caltrans Contract Cost Data site.

One request at a time with a pause. The site returns at most 500 rows per search, so a search
that hits the limit is split by district. Finished item-years are kept, so a stopped run resumes.
"""
import csv
import html
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

SITE = "https://sv08data.dot.ca.gov/results.php"
AGENT = "Mozilla/5.0 (compatible; public-data-fetch)"
LIMIT = 500
PAUSE = 1.5
HERE = Path(__file__).resolve().parent
OUT = HERE.parent / "data" / "bids"
DISTRICTS = [f"{d:02d}" for d in range(1, 13)]
FIELDS = ["item", "description", "unit", "district", "quantity", "price", "date", "contract", "bid_rank"]
CELL = re.compile(r"<td[^>]*>(.*?)</td>", re.S)


def parse(page: str) -> list[dict]:
    """Read the result rows. Raise if the page is an error page rather than an empty result."""
    rows = []
    for chunk in page.split('aria-label="select-row-')[1:]:
        cells = [html.unescape(re.sub(r"<[^>]*>", "", c)).strip() for c in CELL.findall(chunk)]
        item, _, description = cells[0].partition(" - ")
        month, day, year = cells[7].split("-")
        rows.append(dict(zip(FIELDS, [
            item, description, cells[1], cells[2], cells[3].replace(",", ""),
            cells[4].replace("$", "").replace(",", ""), f"{year}-{month}-{day}", cells[8], cells[9]])))
    if not rows and "resultsTableDiv" not in page:
        message = re.search(r"alert\('([^']*)", page)
        raise RuntimeError(message.group(1) if message else "this is not a results page")
    return rows


def search(item: str, year: int, districts: list[str]) -> list[dict]:
    query = [("item", item), ("ob", "0"), ("Year[]", f"y{year}")]
    if len(districts) < 12:
        query += [("DISTRICT[]", d) for d in districts]
    query += [("min", ""), ("max", ""), ("minU", ""), ("maxU", ""), ("unit", "none"), ("start", "Search")]
    request = urllib.request.Request(f"{SITE}?{urllib.parse.urlencode(query)}", headers={"User-Agent": AGENT})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(request, timeout=90) as reply:
                rows = parse(reply.read().decode("latin-1"))
            break
        except OSError:
            if attempt == 2:
                raise
            time.sleep(15)
    time.sleep(PAUSE)
    if len(rows) < LIMIT:
        return rows
    if len(districts) == 1:
        print(f"  warning: {item} {year} district {districts[0]} is cut off at {LIMIT} rows", flush=True)
        return rows
    half = len(districts) // 2
    return search(item, year, districts[:half]) + search(item, year, districts[half:])


def main() -> None:
    plan = json.loads((HERE / "items.json").read_text())
    OUT.mkdir(parents=True, exist_ok=True)
    for item in sys.argv[1:] or plan["items"]:
        expected = 0
        for year in range(plan["first_year"], plan["last_year"] + 1):
            path = OUT / f"{item}-{year}.csv"
            if path.exists():
                expected = sum(1 for _ in path.open()) - 1
                continue
            groups = expected // 330 + 1  # avoid searches that will only be cut off and repeated
            rows = [r for g in range(min(groups, 12)) for r in search(item, year, DISTRICTS[g::min(groups, 12)])]
            expected = len(rows)
            part = path.with_suffix(".part")
            with part.open("w", newline="") as f:
                writer = csv.DictWriter(f, FIELDS)
                writer.writeheader()
                writer.writerows(rows)
            part.rename(path)
            print(item, year, len(rows), flush=True)


if __name__ == "__main__":
    main()
