# bidlens: spec

**User.** An estimator at a road or heavy civil contractor who is pricing a bid, or looking at the results after the bids are opened.

**Core idea.** A past price only means something for a similar quantity, place and date. The tool turns public bid results into a range for the job at hand. When rival bids are known, it also separates two cases that look alike: one bidder is out of line, or the whole job is unusual.

## Acceptance criteria

1. Given an item, a quantity and a district, the tool returns a range meant to hold 80% of bids, and wider flag limits meant to hold 95%.
2. A forecast uses only bids opened before the period being forecast.
3. Given a price, it answers `in line` or `out of line`. With two or more rival prices, it answers `in line`, `bidder alone`, `job is unusual`, `away from rivals`, or `out of line` when the rivals are too mixed to say why. A bid never counts as its own rival.
4. It refuses an item with fewer than 40 past contracts, and warns about a quantity, district or date with little evidence behind it.
5. A few slips in the history, such as a price ten times too high, barely move the range.
6. A whole bid schedule can be checked from a CSV file.
7. On contracts opened after the bids used, coverage, width and error are measured and compared with the data site's own search advice and with statewide prices.

## Out of scope

- Production rates, crew costs, margin and bid strategy. Public bids show prices only.
- Lump sum items, such as mobilization, where quantity carries no information.
- Naming bidders, or claiming that a bid was a mistake or was unbalanced on purpose.
