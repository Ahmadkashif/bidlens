import csv
import importlib.util
import json
import math
from pathlib import Path

import numpy as np
import pytest

from bidlens import cli
from bidlens.bids import from_rows, to_years
from bidlens.lens import read_price
from bidlens.pricing import NotEnoughBids, build_book, fit_curve, rival_gaps
from bidlens.study import run_item, score

ROOT = Path(__file__).resolve().parents[1]


def market(contracts=400, seed=1, level=100.0, slope=-0.2, noise=0.15, jump=None, start=2019.0, years=5.0):
    """Synthetic lettings with a known price rule: big jobs are cheaper, district 4 costs 30% more."""
    rng = np.random.default_rng(seed)
    rows = []
    for i in range(contracts):
        t = start + years * i / contracts
        day = f"{int(t)}-{int((t % 1) * 12) + 1:02d}-{rng.integers(1, 28):02d}"
        qty = float(np.exp(rng.uniform(np.log(50), np.log(50000))))
        district = int(rng.choice([4, 7, 8]))
        job = rng.normal(0, noise)
        for rank in range(1, int(rng.integers(3, 8))):
            price = level * (qty / 1000) ** slope * (1.3 if district == 4 else 1.0) * math.exp(job + rng.normal(0, noise))
            if jump and t >= jump:
                price *= 2
            rows.append({"item": "1", "description": "TEST ITEM", "unit": "TON", "district": f"{district:02d}",
                         "quantity": f"{qty:.1f}", "price": f"{price:.4f}", "date": day,
                         "contract": f"C{i}", "bid_rank": str(rank)})
    return rows


@pytest.fixture(scope="module")
def book():
    return build_book(from_rows(market()))


# 1. A range for an item, quantity and district
def test_range_follows_quantity_and_district(book):
    year = book.curve.as_of
    small, large = (read_price(book, 100, q, 7, year).middle for q in (100, 20000))
    assert small / large == pytest.approx(200 ** 0.2, rel=0.15)
    dear, cheap = (read_price(book, 100, 1000, d, year).middle for d in (4, 7))
    assert dear / cheap == pytest.approx(1.3, rel=0.12)
    r = read_price(book, 100, 1000, 7, year)
    assert r.floor < r.low < r.middle < r.high < r.ceiling


def test_range_holds_the_stated_share_of_later_bids():
    bids = from_rows(market(contracts=900, seed=3))
    rows = run_item((bids, to_years("2022-01-01"), to_years("2024-01-01")))
    result = score(rows, "bidlens")
    assert 0.74 <= result["coverage"] <= 0.87
    assert result["interval_score"] < score(rows, "statewide")["interval_score"]


# 2. Only earlier bids are used
def test_forecasts_cannot_see_later_prices():
    calm, wild = (from_rows(market(jump=j)) for j in (None, 2022.0))
    span = to_years("2022-01-01"), to_years("2022-04-01")
    before, after = run_item((calm, *span)), run_item((wild, *span))
    for method in ("bidlens", "search tips", "statewide"):
        assert np.allclose(before[method], after[method])
    assert not np.allclose(before["price"], after["price"])


# 3. Verdicts
@pytest.mark.parametrize("times,rivals_times,verdict", [
    (1.0, 1.0, "in line"),
    (10.0, 1.0, "bidder alone"),
    (10.0, 10.0, "job is unusual"),
    (1.0, 10.0, "away from rivals"),
    (0.1, 1.0, "bidder alone"),
    (10.0, None, "out of line"),
])
def test_verdicts(book, times, rivals_times, verdict):
    year = book.curve.as_of
    normal = read_price(book, 1, 1000, 7, year).middle
    rivals = [normal * rivals_times * k for k in (0.95, 1.0, 1.08)] if rivals_times else []
    assert read_price(book, normal * times, 1000, 7, year, rivals).verdict == verdict


def test_normal_rivals_never_make_a_job_unusual(book):
    """The price is just past the low limit and not far from low rivals, but those rivals are priced normally."""
    r = read_price(book, 1, 1000, 7, book.curve.as_of)
    price, rival = r.floor * 0.99, r.low * 1.01
    assert read_price(book, price, 1000, 7, book.curve.as_of, [rival, rival]).verdict in ("out of line", "bidder alone")
    assert read_price(book, price, 1000, 7, book.curve.as_of, [price, price]).verdict == "job is unusual"


def test_one_rival_is_not_enough_to_blame_the_bidder(book):
    normal = read_price(book, 1, 1000, 7, book.curve.as_of).middle
    assert read_price(book, normal * 10, 1000, 7, book.curve.as_of, [normal]).verdict == "out of line"


def test_a_wild_bid_cannot_hide_behind_itself():
    """The odd bid must not count among its own rivals, or it drags the middle towards itself."""
    rows = [{"item": "1", "description": "T", "unit": "TON", "district": "04", "quantity": "10", "price": p,
             "date": "2024-01-01", "contract": "A", "bid_rank": str(i + 1)} for i, p in enumerate(["10", "10", "1000"])]
    gaps, others = rival_gaps(from_rows(rows))
    assert gaps[2] == pytest.approx(math.log(100)) and set(others) == {2}


# 4. It refuses or warns when the evidence is thin
def test_too_few_contracts_is_refused():
    with pytest.raises(NotEnoughBids):
        fit_curve(from_rows(market(contracts=20)))


def test_many_bids_on_few_contracts_do_not_count_as_history():
    rows = market(contracts=10)
    many = [{**r, "bid_rank": str(k * 10 + int(r["bid_rank"])), "price": str(float(r["price"]) + k)} for r in rows for k in range(20)]
    with pytest.raises(NotEnoughBids):
        fit_curve(from_rows(many))


def test_warnings(book):
    notes = read_price(book, 100, 9e6, 11, book.curve.as_of + 2).warnings
    assert any("outside the" in n for n in notes)
    assert any("Only 0 past contracts in district 11" in n for n in notes)
    assert any("newest bid" in n for n in notes)
    assert read_price(book, 100, 1000, 7, book.curve.as_of).warnings == []


@pytest.mark.parametrize("price,qty,rivals", [(0, 10, []), (10, -1, []), (float("nan"), 10, []), (10, 10, [5, 0])])
def test_bad_numbers_are_errors(book, price, qty, rivals):
    with pytest.raises(ValueError):
        read_price(book, price, qty, 7, book.curve.as_of, rivals)


# 5. Dirty data and planted slips
def test_slips_in_history_barely_move_the_price():
    rows = market()
    clean = read_price(build_book(from_rows(rows)), 1, 1000, 7, 9).middle
    for r in rows[::25]:
        r["price"] = str(float(r["price"]) * 10)
    dirty = read_price(build_book(from_rows(rows)), 1, 1000, 7, 9).middle
    assert dirty == pytest.approx(clean, rel=0.05)


def test_other_units_zero_prices_and_repeats_are_dropped():
    rows = market(contracts=50)
    n = len(rows)
    extra = [{**rows[0], "unit": "LB"}, {**rows[0], "price": "0"}, dict(rows[0])]
    assert len(from_rows(rows + extra)) == n


# 6. Command line
def run(capsys, *args):
    code = cli.main(list(args))
    return code, capsys.readouterr()


def test_price_and_check_commands(capsys):
    code, out = run(capsys, "price", "390132", "--qty", "5000", "--district", "4", "--json")
    r = json.loads(out.out)
    assert code == 0 and r["low"] < r["middle"] < r["high"]
    code, out = run(capsys, "check", "390132", "--qty", "5000", "--district", "4", "--price", str(r["middle"]))
    assert code == 0 and "in line" in out.out
    code, out = run(capsys, "check", "390132", "--qty", "5000", "--district", "4", "--price", str(r["middle"] * 10))
    assert code == 1 and "out of line" in out.out


def test_unknown_item_is_an_error(capsys):
    code, out = run(capsys, "price", "999999", "--qty", "1", "--district", "4")
    assert code == 2 and "999999" in out.err


def test_sheet_marks_only_the_slip(tmp_path, capsys):
    _, out = run(capsys, "price", "390132", "--qty", "5000", "--district", "4", "--json")
    good = json.loads(out.out)["middle"]
    sheet = tmp_path / "bid.csv"
    sheet.write_text(f"item,quantity,price\n390132,5000,{good}\n390132,5000,{good * 10}\n999999,1,5\n")
    code, out = run(capsys, "sheet", str(sheet), "--district", "4", "--json")
    assert code == 1
    assert [r["verdict"] for r in json.loads(out.out)] == ["in line", "out of line", "not covered"]


# 7. The fetch script reads the site's page layout
def test_fetch_parser_reads_a_row_and_rejects_an_error_page():
    spec = importlib.util.spec_from_file_location("fetch_bids", ROOT / "scripts" / "fetch_bids.py")
    fetch = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fetch)
    cells = ["<a href='x'>390132</a> - HOT MIX ASPHALT (TYPE A)", "TON", "04", "1,590", "$1,285.00", "$185.01",
             "$168150.00", "<span>01-07-2025</span>", "<a>\n04-1Q7004</a>", "1", "M", "TRO"]
    page = '<input aria-label="select-row-1"/></td>' + "".join(f"<td style='x'>{c}</td>" for c in cells)
    assert list(fetch.parse(page)[0].values()) == [
        "390132", "HOT MIX ASPHALT (TYPE A)", "TON", "04", "1590", "1285.00", "2025-01-07", "04-1Q7004", "1"]
    with pytest.raises(RuntimeError):
        fetch.parse("<script>alert('Invalid unit!');</script>")
