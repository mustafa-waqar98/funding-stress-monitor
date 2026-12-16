# Plan: Funding Stress Monitor (Research Notes 3)

Started 2026-12-15 19:00 CT. Four-hour autonomous build. Latest data at start: SOFR 2026-12-14 = 4.14%, IORB = 4.15%.

## Milestones

| # | Target time | Milestone | Done when |
|---|---|---|---|
| M0 | 0:10 | Plan, decisions log, skeleton, git init | PLAN.md, DECISIONS.md, first commit pushed |
| M1 | 0:50 | Daily dataset 2018-now | `data/processed/daily.parquet` with rates, percentiles, volumes, RRP, SRF, reserves, TGA, IORB, RRP rate |
| M2 | 1:15 | Calendar engine | Business days, turns, tax dates, GSE/MBS cycle, Treasury net settlement (history + 3-month projection), tests |
| M3 | 1:30 | Baseline quantile forecast + OOS test (v1) | Pinball loss vs naive benchmarks, pushed |
| M4 | 2:15 | Balance sheet projection + TGA OOS validation; reserve demand curve | Projected reserves path, curve fits, steep point |
| M5 | 2:45 | Forecast v2 (projected reserves, GBM challenger), turns + year-end history and forecast | Forecast table to 60 bd, YE 2026 forecast |
| M6 | 3:00 | Dashboard | `outputs/dashboard.html` + screenshot |
| M7 | 3:40 | Writing | DESK_NOTE, README, LEARNING, Substack draft, RESULTS, RESUME, LICENSE |
| M8 | 4:00 | Clean-clone rerun, look-ahead test, skeptical self-review, final push | REVIEW.md, all tests green |

Stretch (after M8 core is safe): OFR short-term funding monitor features, futures/OIS fair value with worked examples, `data/manual/` templates with rich/cheap flags, Q1 2027 forecasts.

## Work split
- Subagents in parallel for independent data sources: (A) NY Fed Markets API, (B) Treasury Fiscal Data (DTS + auctions), (C) FRED.
- Main session: calendar engine, balance sheet, demand curve, forecast, turns, dashboard, writing.

## Package layout
```
src/config.py          paths, secrets loading
src/data/              fetchers (nyfed, treasury, fred) + build of the daily panel
src/calendar/          business days, turn dates, tax dates, MBS/GSE cycle, Treasury settlement
src/balance_sheet/     Fed balance sheet identity, TGA projection, reserves projection
src/demand_curve/      reserve demand curve estimation
src/forecast/          features (with publication lags), quantile models, benchmarks, backtest
src/turns/             ACT/360 math, turn premia, futures/OIS fair value
src/viz/               dashboard
run_all.py             full pipeline
update.py              daily update command
tests/                 pytest
```
