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

  Calibration for SOFR-IORB: 1.9% of outcomes above the q99 forecast, 1.8% below the q01, 6.8% above the q95.
- **The TGA projection beats no-change at 5-40 business days.** MAE $58bn vs $71bn at 5 days, $65bn vs $85bn at 10, $108bn vs $112bn at 20, $118bn vs $129bn at 40. At 60 days it ties ($152bn vs $149bn). 43 monthly origins, 2023-26.
- **Reserve demand curve.** On the EFFR-IORB curve, reserves (11.4% of bank assets) sit about 0.7pp, or $170bn, past the steep point (12.0%). The local slope is -1.3bp per pp. The NY Fed's real-time estimate is -0.33bp per pp (16 Nov 2026), negative since April 2026.
- **Turn premia by regime** (SOFR-IORB on the turn minus the pre-turn median). Median month-end premium: +7.7bp in 2018-19; +1bp in the ON RRP buffer years (2021-25); +5bp since July 2025. Year-end 2025: +19.5bp (print +22bp).
- **Year-end 2026 forecast:** median +10.5bp, IQR +3.3 to +18.4bp, 90% band -2.7 to +38.7bp. The 99th-percentile print has a median of +23.5bp. Turn cost: 0.3bp in SR1 Dec, 1.4bp in SR1 Jan, 0.7bp in SR3 Z6.

## What failed (and what was done about it)
1. **Constant bill sizes in the TGA projection:** -$245bn bias at 40 days, because Treasury funds the deficit by growing bill auctions. Fix: a financing rule (D11).
2. **Raw quantile regression tails were too narrow:** 4.6% of outcomes above the q99. A split-conformal shift made it worse (pinball 0.92), because it double-counted the held-out year's bias. Fix: widen-only tails from centred pseudo-OOS errors (D14).
3. **Gradient boosting lost** (0.933). It is not used.
4. **The reserve-scarcity feature did not improve the model** out of sample (0.659 vs 0.655; worse calibration). It is not used in the daily model (D13).
5. **An absurd year-end tail:** the first run's 95th percentile for the Dec 31 99th-percentile print was +379bp, learned from Dec 2018, before the SRF. Fix: tails estimated on the SRF era (D15). Now +66bp.
6. **Data source failures:** Fiscal Data auctions stop at 2026-10-22, so the gap was topped up from TreasuryDirect (the two agree on all 179 overlapping auctions). The FRED key in `.env` was malformed at first; it was fixed by the user, and there is a keyless CSV fallback.

## Limitations
See the README. The key ones: policy rates are held constant; the RMP pace comes from news reports; the live tail specification is not separately backtested; there are few year-ends to learn from; the demand curve is an in-sample fit on public weekly data; GDP and bank assets are latest-vintage data.

## Not done (scope cut by the user at 19:17)
LEARNING.md, the clean-clone rerun and a written skeptical self-review were not completed. Stretch goals were dropped: OFR data, rich/cheap against market prices, Q1 2027 notes.
