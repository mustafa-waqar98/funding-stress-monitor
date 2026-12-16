# Funding Stress Monitor

Forecasting repo funding stress and the SOFR distribution from the liquidity calendar (Research Notes 3).

![Dashboard](outputs/dashboard_screenshot.png)

## The problem

With the Fed's overnight reverse repo facility drained (ON RRP: $0.3bn on 15 Dec 2026, down from $2.5tn in 2022-23), and reserves near the bottom of "ample", repo rates spike around month-ends, quarter-ends, year-end, tax dates and big Treasury settlement days. September 2019 and late 2025 are the reference episodes. A STIR or repo desk needs three things, day by day for the next three months:
- where SOFR and TGCR will print relative to IORB;
- how fat the upper tail is (the 99th percentile of SOFR volume, not just the median);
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

- **SOFR-IORB forecast, 2022-26, 14,418 forecasts at 1-60 days:** average pinball loss **0.655bp, vs 0.826bp** for the best naive rule (same day last month), **21% lower**. On month-end turns it is **1.10 vs 1.37bp (−20%)**. Tail calibration: 1.9% of outcomes fell above the 99th percentile forecast and 6.8% above the 95th. The same model cuts loss **28%** for the 99th-percentile print (0.945 vs 1.321) and **20%** for TGCR-IORB (0.588 vs 0.731).
- **Gradient boosting lost** (pinball 0.933), so the linear quantile model stays. Adding a reserve-scarcity term did not help out of sample.
- **TGA projection, 43 monthly origins 2023-26:** mean absolute error $65bn at 10 business days, vs $85bn for no-change. $118bn vs $129bn at 40 days; a tie at 60. Holding bill auction sizes constant instead was badly biased (−$245bn at 40 days). That is why a financing rule is used.
- **Where we sit on the curve (in-sample fit):** reserves are 11.4% of bank assets (about $3.0tn), past the 12.0% steep point by about $170bn. The local slope is −1.3bp per pp. The NY Fed's elasticity is milder: −0.33 (16 Nov 2026).
- **Year-end call:** SOFR **+10bp vs IORB (about 4.25%) on 31 Dec 2026**, IQR +3 to +18bp, 90% band −3 to +39bp; back near flat by 5 Jan. The turn is worth 1.4bp in SR1 Jan and 0.7bp in SR3 Z6. See `DESK_NOTE.md`.

## How to run

```bash
pip install -r requirements.txt
# FRED API key: put it in .env (either FRED_API_KEY=... or the bare key). Optional:
# without it the code falls back to FRED's keyless CSV download.
python3 run_all.py                 # full pipeline, ~15 min (the backtest is most of it)
python3 run_all.py --skip-backtest # reuse the last backtest, ~6 min
python3 update.py                  # daily: re-download everything and rebuild the forecast and dashboard
python3 -m pytest -q               # tests: calendar, balance sheet identity, ACT/360, no look-ahead
```

Outputs: `outputs/dashboard.html` (open in a browser), `forecast.csv`, `year_end_forecast.csv`, `liquidity_projection.csv`, `backtest_scores*.csv`, `tga_backtest_scores.csv`, `turn_premia*.csv` and `summary.json`.

## Repository map

```
src/data/          fetchers: nyfed.py, treasury.py, fred.py; build.py makes the daily panel
src/calendar/      business_days.py, events.py (turns, taxes, GSE cycle), settlement.py (Treasury cash)
src/balance_sheet/ identity.py, projection.py (TGA + reserves), validate.py (TGA out-of-sample test)
src/demand_curve/  curve.py (fits, steep point, rolling slope)
src/forecast/      features.py (publication lags), models.py (QR, GBM, benchmarks), backtest.py, pipeline.py
src/turns/         act360.py (SR1/SR3/OIS math), premia.py (turn history by regime)
src/viz/           dashboard.py
DECISIONS.md       every judgment call and why     PROGRESS.md   status and how to resume
DESK_NOTE.md       year-end note for the desk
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
