# Decisions log

Each entry: the decision, then the reason. Newest at the bottom.

## Setup

**D1. FRED access.** At start `.env` held a 14-character value that FRED rejected (keys are 32 lowercase alphanumerics). The user then replaced it with a bare 32-character key (no `FRED_API_KEY=` prefix). `src/config.fred_api_key()` accepts either form. If the API fails, the code falls back to FRED's keyless CSV download (`fredgraph.csv`). Reason: the work should not depend on one access path.

**D2. Package layout.** `src/` is the package, with one subpackage per module (`src.data`, `src.calendar`, ...), run from the repo root. Reason: the brief names these modules. `src/calendar` does not shadow the standard library `calendar` because `src/` itself is never put on `sys.path`.

**D3. Raw and processed data are not committed** (`data/raw/`, `data/processed/` are gitignored). Everything is re-downloaded by `python run_all.py`. Small output tables (forecasts, backtest metrics) are committed under `outputs/`. Reason: the repo stays small, and a clean clone proves the pipeline reproduces from public sources.

## Current policy state (checked 2026-12-15, not assumed)

**D4. Fed policy settings** come from the Board's implementation note of 2026-12-09 (read directly from federalreserve.gov):
- Target range 4.00-4.25% (a 25bp hike), IORB 4.15% from 2026-12-10, ON RRP offering rate 4.00% with a $160bn per-counterparty limit, standing repo minimum bid 4.25% with no aggregate limit stated, primary credit 4.25%.
- Balance sheet: roll over all Treasury principal at auction; reinvest all agency MBS principal into Treasury bills; "when appropriate, increase SOMA holdings through purchases of Treasury bills and, if needed, other Treasury securities with remaining maturities of 3 years or less" to keep reserves ample.

**D5. Reserve management purchase (RMP) pace.** The implementation note gives no size. News reports (not verified on newyorkfed.org: the NY Fed's statements page shows nothing after 2026-12-02) say the NY Fed restarted RMPs on 2026-12-11 at about $10bn of bills between Dec 14 and Jan 14, after a pause since mid-August. Baseline assumption: RMPs add **$10bn per month** to reserves, with scenarios at $0 and $40bn per month. MBS paydowns reinvested into bills leave total SOMA unchanged, so they have no reserve effect. Reason: use the documented policy, size the unverified part conservatively, and show sensitivity.

## Conventions

**D6. Publication timing and the forecast origin.** A forecast made "as of day t" is made at the close of business on t. It may use: SOFR/TGCR/BGCR/EFFR up to t-1 (published ~8:00 ET / 9:00 ET on the next business day, so day t's fixing is not known at t's close); ON RRP and SRF results up to t (same-day publication); the DTS/TGA up to t-1 (published 4pm the next business day); H.4.1 Wednesday levels published by Thursday 4:30pm ET on or before t; H.8 bank assets about 9 days after the week ends; GDP about 30 days after the quarter ends. Horizon h = 1 is the next business day after t. SOFR revisions: the NY Fed can republish the same morning if an error is above 1bp. We use the final published value. This is a small look-ahead (minutes), which we accept and note.

**D7. Business days.** History uses the days SOFR was actually published. Future days are weekdays minus US federal holidays and Good Friday (SIFMA usually recommends a full close). A test checks this rule against the 2018-2026 SOFR publication dates.

**D8. Units.** Spreads are in basis points. Balances are in $bn. Rates are in percent. Day count is ACT/360 for SOFR, EFFR and repo.

## Scope change (user, 2026-12-15 19:17)

**D9. Reduced scope.** Usage is tight: medium effort, at most 2 subagents, no stretch goals. Priority: v1 committed, dashboard, DESK_NOTE (year-end call), Substack draft, README; then LEARNING, RESULTS, RESUME if budget allows.

## Modelling

**D10. Reserves projection assumptions.** ON RRP stays at its latest level (about $0.3bn, so no buffer left). Foreign official RRP and other liabilities stay flat. Currency grows at its trailing 52-week pace. RMPs add $10bn/month (D5).

**D11. Treasury settlement projection.** Announced auctions are used exactly. Beyond the announced window, regular series are rolled forward on their usual cadence and size. On top of that, a financing rule applies: on each projected bill settlement day, net bill issuance absorbs the projected deficit since the previous bill day. Reason: holding bill sizes fixed under-projected the TGA by $245bn at 40 business days in the 2023-26 backtest (bias). With the rule, the bias is -$35bn and the MAE beats no-change at 5-40 days. Maturities use the MSPD (outstanding by CUSIP, net of buybacks) minus the NY Fed SOMA holdings as of the origin. Bills are converted to cash using the latest 13-week discount rate.

**D12. Steepness threshold.** The demand curve is called "steep" where the slope is below -1bp per percentage point of reserves/bank assets. That is about $260bn of reserves per bp at today's bank assets. It is a judgment call, and the results show the distance at -0.5 and -2 as well.

**D13. Model selection (OOS 2022-01 to 2026-12, SOFR-IORB, origins every 5th business day, h = 1-60, quarterly refits).** Average pinball loss: QR with widened tails 0.655 bp; same plus a reserve-scarcity term 0.659 (turn days 1.134 vs 1.099, q95 exceedance 9.3% vs 6.8%); raw QR 0.678; GBM 0.933; best naive (same day last month) 0.826. Chosen: QR with widened tails, no reserve term. Projected reserves enter the analysis through the demand-curve overlay (dashboard, desk note), not the daily model. Reason: the reserve term did not improve out-of-sample accuracy. Its effect is already proxied by the last turn premia and ON RRP usage, which move with scarcity faster than weekly H.4.1 reserves. GBM is rejected: it does not win.

**D14. Tail calibration.** Raw linear QR tails were too narrow out of sample (4.6% above q99). A split-conformal shift was tried and made it worse (pinball 0.92), because it double-counted the held-out year's level bias. Final: widen each tail to at least the model median plus centred pseudo-OOS error quantiles from the last 12 months of the training window, split by turn and non-turn targets.

**D15. Year-end tail re-specified (SRF-era tails).** The first live run put the 95th percentile of the 99th-percentile SOFR print on 2026-12-31 at +379bp vs IORB (and SOFR's own 95th at +63bp). That is not defensible. With only eight year-ends in the sample, the linear year-end effect at the 95th quantile is fitted to the December 2018 print (+385bp), which happened before the Fed had a standing repo backstop. Since the Standing Repo Facility began (2021-07-29; minimum bid IORB+10bp, now with no aggregate limit), the highest 99th-percentile print has been +55bp (2024-09-30). The highest SOFR print has been +32bp (2025-10-31). Fix: the forecast now combines two fits of the same model. The 25th-75th percentiles come from the full-sample fit (more data; the two medians differ by under 2bp at year-end). The 1st, 5th, 95th and 99th percentiles come from a fit on SRF-era data only. Dec 31 after the fix: p99 print 95th percentile about +66bp (was +379), SOFR 95th about +39bp (was +63). A hard cap was considered and rejected: the re-specified tails already sit near the SRF-era record, and a cap would hide the reasoning. Caveat: the out-of-sample backtest (D13) scores the full-sample specification. The SRF-era tail fit has too few years of out-of-sample data to score separately, and RESULTS.md says so.
