# bidlens

A unit price on a road bid can look wrong because the bidder slipped, or because the job itself is unusual. Past bids alone cannot tell these apart, and averages hide how much price depends on quantity and place.

bidlens turns 81,000 public California road bids into a price range for your quantity, district and date. When rival bids are known, it says whether one bidder is out of line or the whole job is.

![Demo page: a price range by quantity and three real bid openings](demo/screenshot.png)

## Quick start

```sh
uv run bidlens demo            # offline, writes demo/index.html
uv run bidlens items           # the 20 pay items covered
uv run bidlens price 390132 --qty 5000 --district 4
uv run bidlens check 390132 --qty 5000 --district 4 --price 95 --rivals 140,152,149
```

These use the price book that ships with the code. To rebuild it from the public bids (about an hour, one search at a time):

```sh
uv run python scripts/fetch_bids.py
uv run bidlens build
uv run bidlens study
```

## How it works

1. **Quantity.** For each pay item, a line with bends is fitted to price against quantity, on log scales. Odd prices get less say.
2. **Place and time.** Each district may sit above or below the state. Districts with few bids stay close to the state. Newer bids count more: weight halves every two years.
3. **Range.** The range is not assumed. It comes from how far off earlier forecasts were. The inner range aims to hold 80% of bids and the flag limits 95%.
4. **Rivals.** A flagged price is compared with the middle of the other bids. If the rivals are out of the normal range on the same side, the verdict is `job is unusual`. If the price is far from the rivals, it is `bidder alone`. Anything between stays `out of line`.

These are small statistical fits that take seconds. No language model is used.

## Measured results

We priced 3,300 items on contracts opened from January 2025 to December 2026, using only earlier bids each time, and compared them with 18,989 real bids. The settings were chosen on earlier years. The main baseline is the advice on the data site itself: same district, last three years, similar quantity.

| Method | Bids inside the 80% range | Usual width, high over low | Usual miss | Interval score (lower is better) |
|---|---|---|---|---|
| **bidlens** | 81% | 4.0 times | 27% | 2.41 |
| Site's search advice | 82% | 4.5 times | 30% | 2.43 |
| Statewide prices | 81% | 10.1 times | 56% | 3.40 |

**The lead over the site's own advice is small**: a range about 11% narrower, but almost the same score, because some misses cost bidlens more. On 2023 and 2024 the lead was larger (2.33 against 2.56). The gain over statewide prices is large.

**Planted slips.** We changed real bids by a known amount and counted how many were flagged.

| Slip | bidlens | bidlens with rivals | Site's search advice |
|---|---|---|---|
| None (false alarms) | 4.2% | 7.7% | 6.1% |
| Ten times too high | 91% | 96% | 92% |
| Double | 22% | 33% | 25% |
| Half | 30% | 38% | 36% |
| Ten times too low | 81% | 86% | 85% |

History alone catches misplaced decimals and misses most doubled or halved prices. Rivals help, at the cost of more false alarms.

**Who is out of line.** Of 765 bids flagged by history that had rivals to compare, 222 (29%) had rivals that were high or low in the same way, so the job was unusual. In 315 (41%) the bidder was alone. The other 228 (30%) were unclear.

## Limits

- **Ranges are wide.** Four times from low to high is normal for one unit price. This finds slips. It does not set your price.
- Public bids show the price and not the reason. Depth, access, night work and hauling distance are not in the data.
- 20 common pay items, California state highway work only, 2019 to 2026.
- Lump sum items are not covered.
- A flag does not prove a mistake or an unbalanced bid.

This is not legal, tax or bidding advice.

## Data

Caltrans contract cost data. No bid file is in this repo, only fitted curves. See [DATA_LICENSES.md](DATA_LICENSES.md).

## Licence

MIT, for the code.
