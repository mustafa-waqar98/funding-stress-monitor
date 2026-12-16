# Progress

## Status (2026-12-15 ~20:20 CT)
Done:
- Data pipeline (NY Fed, Treasury DTS/auctions/MSPD, FRED, NY Fed RDE), daily panel.
- Calendar engine incl. Treasury settlement; TGA/reserves projection with OOS validation.
- Reserve demand curve; quantile forecast with OOS backtest (pinball -21% vs best naive; -20% on turns).
- Year-end tail fix (DECISIONS D15): full-sample centre, SRF-era tails.
- Dashboard (outputs/dashboard.html + screenshots), DESK_NOTE.md, README.md, LICENSE, CI, 27 tests.
- Substack draft in substack/ (gitignored, never committed).

Not done (user cut scope at 19:17: no stretch goals): LEARNING.md, RESULTS.md, RESUME.md, clean-clone rerun and skeptical self-review.

Next, in order: RESULTS.md, RESUME.md, LEARNING.md, a clean-clone rerun (`git clone ... && python3 run_all.py`), REVIEW.md.

Resume commands (repo root):
- `python3 run_all.py --skip-backtest`  (~6 min, refreshes forecast + dashboard from cached data)
- `python3 update.py`  (re-downloads everything first)
- `python3 run_all.py`  (~15 min incl. backtest)
- `python3 -m pytest -q`
