# Progress

## v1 (2026-12-15 ~19:45 CT)
Done:
- Data: NY Fed (SOFR/TGCR/BGCR/EFFR with percentiles and volumes, ON RRP, repo/SRF, SOMA), Treasury (DTS TGA and flows, auctions 1990-now incl. announced, MSPD), FRED (H.4.1, IORB, RRP rate, bank assets, GDP), NY Fed reserve demand elasticity.
- Calendar engine: business days (matches every SOFR date since 2018), turns, tax dates, GSE/MBS cycle, Treasury settlement (announced + rolled forward + maturities net of SOMA).
- TGA projection with financing rule; OOS-validated 2023-26 (beats no-change at 5-40 bd).
- Demand curve module (exponential, time-shifting).
- Quantile regression forecast with tail widening; OOS 2022-26: pinball 0.655 vs 0.826 best naive (-21%), q99 exceedance 1.9%.
Next: run_all.py, live forecast + year-end, GBM challenger, dashboard, DESK_NOTE, Substack, README.
Resume: `python3 -m src.data.build` then scratch backtest; soon `python3 run_all.py`.
