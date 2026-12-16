# Funding Stress Monitor

Forecasting repo funding stress and the SOFR distribution from the liquidity calendar.

**In 30 seconds.**
- A daily forecast of SOFR, TGCR and the 99th-percentile SOFR print relative to IORB, 1-60 business days ahead. It is built from public data and a calendar of Treasury settlements, tax dates, the GSE cycle and turns.
- Out of sample over 2022-26 it beats the best naive rule by about 20% on pinball loss, including on month-end turns.
- **A pre-registered call.** The year-end 2026 forecast is frozen with a SHA-256 checksum (`forecasts/`). `score_call.py` grades it on 5 Jan 2027.
- **An honest negative result.** A "lend term GC across the turn" trade backtest shows that the model adds no alpha at fair value. The edge comes from the spread demanded, and a no-model rule does almost as well (`RESULTS.md`).

**Read first:** [`DESK_NOTE.md`](DESK_NOTE.md) (the year-end call, one page) → [`RESULTS.md`](RESULTS.md) (what worked and what failed) → [`DECISIONS.md`](DECISIONS.md) (every judgment call) → [`REVIEW.md`](REVIEW.md) (a skeptical review of this repo).

![Dashboard](outputs/dashboard_screenshot.png)

## The problem

With the Fed's overnight reverse repo facility drained (ON RRP: $0.3bn on 15 Dec 2026, down from $2.5tn in 2022-23), and reserves near the bottom of "ample", repo rates spike around month-ends, quarter-ends, year-end, tax dates and big Treasury settlement days. September 2019 and late 2025 are the reference episodes. A STIR or repo desk needs three things, day by day for the next three months:
- where SOFR and TGCR will print relative to IORB;
- how fat the upper tail is (the 99th percentile of the volume-weighted SOFR rate distribution, not just the median);
- how close the system is to the steep part of the reserve demand curve.

Most of the drivers are on the calendar, and that is the edge.

## Approach

1. **Daily dataset, 2018 to today**, all from public APIs. SOFR, TGCR, BGCR and EFFR with 1st-99th percentiles and volumes; ON RRP and repo/SRF operations; SOMA holdings by CUSIP (NY Fed Markets API). The daily TGA and Treasury cash flows from the Daily Treasury Statement. Auctions back to 1990, including announced ones, from Fiscal Data and TreasuryDirect. Outstanding debt by CUSIP (MSPD). H.4.1 balance sheet, IORB, ON RRP rate, bank assets and GDP from FRED. The NY Fed's published reserve demand elasticity. The Fed's latest policy settings come from the 9 Dec 2026 implementation note (`DECISIONS.md` D4).
2. **Liquidity calendar engine.** It flags every business day: turns, tax dates, the GSE/MBS cash cycle, and net Treasury cash settlement. Settlement uses announced auctions exactly, rolls later ones forward with a deficit-financing rule, and counts maturities from the MSPD net of Fed holdings. The business-day rule reproduces every SOFR publication date since 2018.
3. **TGA and reserves projection** from the Fed balance sheet identity (reserves = assets − currency − TGA − RRP − other), with explicit assumptions (RMP pace, ON RRP flat, currency trend). The TGA projection is validated out of sample.
4. **Reserve demand curve.** Weekly EFFR/SOFR/TGCR spreads against reserves/bank assets (and /GDP), in exponential form, with and without a time drift. It is compared with the NY Fed's real-time elasticity.
5. **Forecast.** Quantile regression (1st to 99th percentiles) of SOFR−IORB, TGCR−IORB and the 99th-percentile print, 1-60 business days ahead. Features: the target date's calendar flags, the last comparable turn premia and facility usage. Publication lags are enforced: SOFR for day t is only known on t+1. Tails are widened with recent out-of-sample errors and estimated on the SRF era.
6. **Turns and futures.** Turn premia history by regime. ACT/360 conventions for SR1 (arithmetic average) and SR3 (compounded), with the turn's day-count weight.

## Headline results

All figures are out of sample unless marked; they come from `outputs/`.

- **SOFR-IORB forecast, 2022-26, 14,418 forecasts at 1-60 days:** average pinball loss **0.655bp, vs 0.826bp** for the best naive rule (same day last month), **21% lower**. On month-end turns it is **1.10 vs 1.37bp (−20%)**. Tails are still too thin: 1.9% of outcomes fell above the 99th-percentile forecast (nominal 1%) and 6.8% above the 95th (nominal 5%). The same model cuts loss **28%** for the 99th-percentile print (0.945 vs 1.321) and **20%** for TGCR-IORB (0.588 vs 0.731).
- **Gradient boosting lost** (pinball 0.933), so the linear quantile model stays. Adding a reserve-scarcity term did not help out of sample.
- **TGA projection, 43 monthly origins 2023-26:** mean absolute error $65bn at 10 business days, vs $85bn for no-change. $118bn vs $129bn at 40 days; a tie at 60. Holding bill auction sizes constant instead was badly biased (−$245bn at 40 days). That is why a financing rule is used.
- **Where we sit on the curve (in-sample fit):** reserves are 11.4% of bank assets (H.4.1 weekly, $2.99tn), past the 12.0% steep point by about $170bn. That distance depends on the steepness threshold: from $588bn past it (−0.5bp/pp) to $245bn short of it (−2bp/pp). The local slope of the full-sample curve is −1.3bp per pp (the rolling 2-year fit on the dashboard is steeper, about −2.5). The NY Fed's elasticity is milder: −0.33 (16 Nov 2026).
- **Year-end call:** SOFR **+10bp vs IORB (about 4.25%) on 31 Dec 2026**, IQR +3 to +18bp, 90% band −3 to +39bp; back near flat by 5 Jan. The year-end turn alone is worth 0.9bp in SR1 Jan and 0.4bp in SR3 Z6. Counting all the month-ends in each contract's window, it is 1.4bp and 0.7bp. See `DESK_NOTE.md`.
- **Turn trade backtest (65 month-ends):** lending 1-week GC at the model's fair value loses (29% hit rate, −1.4bp), because the median under-prices turns. Lending at fair + 6bp wins 91% of the time, but a no-model rule wins 89%. So it is not model alpha.

## How to run

```bash
pip install -r requirements.txt
# FRED API key: put it in .env (either FRED_API_KEY=... or the bare key). Optional:
# without it the code falls back to FRED's keyless CSV download.
python3 run_all.py                 # full pipeline, ~15 min (the backtest is most of it)
python3 run_all.py --skip-backtest # reuse the last backtest, ~6 min
python3 update.py                  # daily: re-download everything and rebuild the forecast and dashboard
python3 -m pytest -q               # 29 tests: calendar, balance sheet identity, ACT/360, no look-ahead, call scoring
python3 score_call.py              # on/after 5 Jan 2027: verify the frozen forecast's checksum and score it
```

Outputs: `outputs/dashboard.html` (open in a browser), `forecast.csv`, `year_end_forecast.csv`, `liquidity_projection.csv`, `backtest_scores*.csv`, `tga_backtest_scores.csv`, `turn_premia*.csv` and `summary.json`.

## Repository map

```
src/data/          fetchers: nyfed.py, treasury.py, fred.py; build.py makes the daily panel
src/calendar/      business_days.py, events.py (turns, taxes, GSE cycle), settlement.py (Treasury cash)
src/balance_sheet/ identity.py, projection.py (TGA + reserves), validate.py (TGA out-of-sample test)
src/demand_curve/  curve.py (fits, steep point, rolling slope)
src/forecast/      features.py (publication lags), models.py (QR, GBM, benchmarks), backtest.py, pipeline.py
src/turns/         act360.py (SR1/SR3/OIS math), premia.py (turn history by regime), trade_backtest.py
src/viz/           dashboard.py
forecasts/         frozen year-end forecast + SHA-256 checksum (scored by score_call.py)
DESK_NOTE.md       year-end note for the desk      RESULTS.md    findings, failures, limitations
DECISIONS.md       every judgment call and why     REVIEW.md     skeptical review of this repo
LEARNING.md        the plumbing and each module explained, with self-test questions
PROGRESS.md        status and how to resume
```

## Limitations

- **Fed policy is held constant.** IORB is assumed unchanged and the forecasts are spreads to IORB. The RMP pace ($10bn/month) is taken from news reports, not an official statement.
- **The live tails are not backtested.** They come from an SRF-era fit (D15). The out-of-sample scores are for the full-sample specification; the SRF era is too short to score the tail fit separately.
- **Few turns to learn from.** There are only eight year-ends, five of them in the SRF era. Tail estimates on turns are uncertain, which is why they are shown as wide bands.
- **The reserve demand curve is an in-sample fit on weekly public data.** The steep point depends on a chosen threshold (−1bp per pp). It disagrees in level with the NY Fed estimate, which uses confidential daily data.
- **The TGA projection is approximate.** It assumes Treasury keeps its cash roughly flat through bill sizing, and it ignores cash-management bills it cannot see and buybacks. Its edge over no-change is modest.
- **Data vintages.** H.8 bank assets and GDP are latest-vintage, not real-time vintages. The SOFR-day definition uses final published values.

## Licence

MIT. See `LICENSE`.
