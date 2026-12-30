# Data source and terms

## Caltrans contract cost data

- **Source:** California Department of Transportation, Contract Cost Data, https://sv08data.dot.ca.gov/
- **Fetched:** 2026-12-30 and 2026-12-31 with `scripts/fetch_bids.py`: 20 pay items, 2019 to 2026, one search at a time with a pause.
- **Terms:** "In general, information presented on this website, unless otherwise indicated, is considered in the public domain. It may be distributed or copied as permitted by law." (Caltrans conditions of use, https://dot.ca.gov/conditions-of-use, dated July 19, 2021, read 2026-12-30.)
- **Personal data:** none. The data gives a bid's rank and price, not the bidder's name.
- **In the repo:** no bid file. `src/bidlens/pricebook.json` holds fitted curves for each item. `examples/lettings.json` holds three bid openings. `study/results.json` holds summary results.

The MIT licence covers our code only.
