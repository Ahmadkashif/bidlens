# Status: done

- **Tests:** `uv run pytest` gives `25 passed`, run from a clean copy without the downloaded bids.
- **Demo:** `uv run bidlens demo`, offline, under a second after install.
- **Checked:** 2026-12-31.

| # | Acceptance criterion | Evidence |
|---|---|---|
| 1 | An 80% range and 95% flag limits | `test_range_follows_quantity_and_district`, `test_range_holds_the_stated_share_of_later_bids`; 81% held on real later bids |
| 2 | Only earlier bids are used | `test_forecasts_cannot_see_later_prices` |
| 3 | Verdicts, and no bid is its own rival | `test_verdicts`, `test_normal_rivals_never_make_a_job_unusual`, `test_one_rival_is_not_enough_to_blame_the_bidder`, `test_a_wild_bid_cannot_hide_behind_itself` |
| 4 | Refuses or warns on thin evidence | `test_too_few_contracts_is_refused`, `test_many_bids_on_few_contracts_do_not_count_as_history`, `test_warnings` |
| 5 | Slips in the history barely move the range | `test_slips_in_history_barely_move_the_price` |
| 6 | A schedule is checked from a CSV file | `test_sheet_marks_only_the_slip` |
| 7 | Compared with the site's advice and statewide prices | `study/results.json`, tables in the README |

The tests use made-up bids. All measured results come from the real Caltrans bids.

## Known gaps

- The lead over the data site's own search advice is small: interval score 2.41 against 2.43.
- Ranges are wide, about four times from low to high.
- Most doubled or halved prices are not caught.
- 20 pay items in one state.
