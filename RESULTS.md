# Results, failures and limitations

All numbers come from `outputs/` (run of 2026-12-15, data through the 14 Dec SOFR fixing).

## Findings
- **The calendar model beats naive rules out of sample** (2022-01 to 2026-12, origins every 5th business day, h = 1-60, quarterly refits, 14,418 forecasts per target). Average pinball loss:

  | Target | Model | Best naive | Change |
  |---|---|---|---|
  | SOFR-IORB | 0.655 | 0.826 | -21% |
  | SOFR-IORB, turn days | 1.10 | 1.37 | -20% |
  | 99th-percentile print | 0.945 | 1.321 | -28% |
  | TGCR-IORB | 0.588 | 0.731 | -20% |

  Calibration for SOFR-IORB: 1.9% of outcomes above the q99 forecast, 1.8% below the q01, 6.8% above the q95. The extreme tails are still about twice too thin, and the naive rules are better calibrated at q99 (0.9%) even though they lose on pinball. For TGCR, 3.1% fell below the q01.
- **The TGA projection beats no-change at 5-40 business days.** MAE $58bn vs $71bn at 5 days, $65bn vs $85bn at 10, $108bn vs $112bn at 20, $118bn vs $129bn at 40. At 60 days it ties ($152bn vs $149bn). 43 monthly origins, 2023-26.
- **Reserve demand curve.** On the EFFR-IORB curve, reserves (11.4% of bank assets, weekly H.4.1) sit about 0.65pp, or $170bn, past the steep point (12.0%). With the steepness threshold at −0.5 or −2bp per pp instead of −1, the distance is $588bn past or $245bn short; with a time drift it is $409bn past. The local slope is -1.3bp per pp. The NY Fed's real-time estimate is -0.33bp per pp (16 Nov 2026), negative since April 2026.
- **Turn premia by regime** (SOFR-IORB on the turn minus the pre-turn median). Median month-end premium: +7.7bp in 2018-19; +1bp in the ON RRP buffer years (2021-25); +5bp since July 2025. Year-end 2025: +19.5bp (print +22bp).
- **Year-end 2026 forecast:** median +10.5bp, IQR +3.3 to +18.4bp, 90% band -2.7 to +38.7bp. The 99th-percentile print has a median of +23.5bp. Year-end turn cost: 0.3bp in SR1 Dec, 0.9bp in SR1 Jan, 0.4bp in SR3 Z6. Including the other month-ends in each window (Jan 29, Feb 26): 0.3, 1.4 and 0.7bp. `summary.json` reports the all-turns figure.

## Turn trade backtest (lend 1-week GC across each turn at model fair + X)
65 month-ends since July 2021. The forecast is made at the close of the business day before the trade, with the model refit using only earlier data. The comparison is against the realized overnight TGCR roll, measured as a spread to IORB.

| X | Hit rate | Avg edge (bp) | Avg $ per $1bn | Worst (bp) | No-model rule hit / avg |
|---|---|---|---|---|---|
| 0 | 29% | −1.4 | −2,641 | −12.0 | 15% / −1.7 |
| 3 | 82% | +1.6 | +3,282 | −9.0 | 80% / +1.3 |
| 6 | 91% | +4.6 | +9,205 | −6.0 | 89% / +4.3 |
| 10 | 97% | +8.6 | +17,102 | −2.0 | 97% / +8.3 |

**It does not work as model alpha.** At X=0 the trade loses, because the model's median under-prices turns. The bias is −1.4bp overall, −2.8bp since July 2025, −3.9bp on year-ends, and 9bp too low at year-end 2025. The positive numbers at X≥3 come from the spread X itself, and a no-model rule does almost as well. The model's error on the roll is only slightly smaller (MAE 1.84 vs 1.96bp). There are no public historical term GC quotes, so the backtest cannot check whether fills at fair + X were realistic. The desk note was revised: GC is now priced off TGCR, the fair value is corrected for the turn bias, and the trade is framed as offering term cash at IORB+12bp, not as alpha.

## What failed (and what was done about it)
1. **Constant bill sizes in the TGA projection:** -$245bn bias at 40 days, because Treasury funds the deficit by growing bill auctions. Fix: a financing rule (D11).
2. **Raw quantile regression tails were too narrow:** 4.6% of outcomes above the q99. A split-conformal shift made it worse (pinball 0.92), because it double-counted the held-out year's bias. Fix: widen-only tails from centred pseudo-OOS errors (D14).
3. **Gradient boosting lost** (0.933). It is not used.
4. **The reserve-scarcity feature did not improve the model** out of sample (0.659 vs 0.655; worse calibration). It is not used in the daily model (D13).
5. **The turn trade is not model alpha** (see above): the median under-prices turns in the drained regime.
6. **An absurd year-end tail:** the first run's 95th percentile for the Dec 31 99th-percentile print was +379bp, learned from Dec 2018, before the SRF. Fix: tails estimated on the SRF era (D15). Now +66bp.
7. **Data source failures:** Fiscal Data auctions stop at 2026-10-22, so the gap was topped up from TreasuryDirect (the two agree on all 179 overlapping auctions). The FRED key in `.env` was malformed at first; it was fixed by the user, and there is a keyless CSV fallback.

## Limitations
See the README. The key ones: policy rates are held constant; the RMP pace comes from news reports; the live tail specification is not separately backtested; there are few year-ends to learn from; the demand curve is an in-sample fit on public weekly data; GDP and bank assets are latest-vintage data.

## Not done
A clean-clone rerun. Stretch goals were dropped: OFR data, rich/cheap against market prices, Q1 2027 notes. LEARNING.md and a skeptical review (REVIEW.md) were added afterwards.
