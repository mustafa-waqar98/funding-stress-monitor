# US Funding: Year-end 2026 turn preview. Expect a +10bp print, sized for a +40bp tail

**15 December 2026 | STIR / Repo | Data through the 14 Dec SOFR fixing**

**Bottom line.** We expect SOFR to fix **+10bp over IORB (IORB 4.15%, so SOFR about 4.25%) on Thursday 31 December**. The interquartile range is +3 to +18bp and the 90% band is −3 to +39bp. We expect it back near flat by 5 January. That is a smaller premium than last year's +22bp. Two things keep it from shrinking further. The ON RRP buffer is empty ($0.3bn). And reserves (11.4% of bank assets on the latest weekly H.4.1, $2.99tn; about $3.02tn on our daily estimate) are on the steep side of our reserve demand curve, about $170bn past the point where it turns steep on our central specification. The year-end turn alone is worth 0.9bp in January SR1 and 0.4bp in SR3 Z6. In repo, lend term across the turn above IORB+12bp.

## Forecast: SOFR minus IORB, bp

| | 5th | 25th | Median | 75th | 95th | TGCR median | SOFR 99th-pct print (median / 95th) |
|---|---|---|---|---|---|---|---|
| Last week of Dec (21-30 Dec) | −8 to −5 | −1 | +0.5 to +0.9 | +3 to +4 | +12 to +15 | −1 | +9 to +10 / +22 to +27 |
| **Thu 31 Dec (applies 4 days)** | **−3** | **+3** | **+10.5** | **+18** | **+39** | **+5** | **+24 / +66** |
| Mon 4 Jan | −4 | −1 | +2 | +6 | +20 | 0 | +11 / +32 |
| 5-8 Jan | −6 | −1 | +0.7 | +4 | +13 | −1 | +9 / +23 |

The model is a quantile regression on the calendar of each target date (turns, tax dates, coupon settlements, the GSE cycle), the last comparable turn premia, and ON RRP and SRF usage. Its tails are estimated on the standing-repo-facility era only (from July 2021; see DECISIONS.md D15). It assumes IORB stays at 4.15% (the next FOMC is late January).

## Drivers

1. **No buffer left.** From 2022 to 2024, Treasury's cash rebuilds were funded by money funds leaving a $2.5tn ON RRP. Today ON RRP holds $0.3bn (plus $330bn of foreign official RRP, which does not move). Every dollar of net settlement now comes straight out of reserves.
2. **Reserves are on the slope.** Our fit of weekly EFFR−IORB on reserves/bank assets puts the steep point (a slope of −1bp per pp of bank assets) at 12.0%. We are at 11.4%, so another 1pp of reserves ($263bn) drained costs about 1.3bp. The distance is sensitive to that threshold: at −0.5bp/pp we are $588bn past the steep point, at −2bp/pp still $245bn short of it. The direction is robust; the dollar figure is not. The NY Fed's real-time elasticity is milder, at −0.33bp per pp (68% band −0.54 to −0.11, 16 Nov). Both agree on the direction: the NY Fed measure has been negative since April 2026, after slightly positive readings from October 2025 to March 2026.
3. **The calendar.** Dec 31 brings the 2y/5y/7y and 2y FRN settlements: about $248bn of coupons against $148bn maturing, plus a bill roll, for **+$94bn of net cash at face value** before any bill paydown. Treasury usually offsets some of this with smaller bill auctions. Our financing rule nets it to about +$42bn. Dec 28 is the MBS payment date, so GSE cash leaves repo before the turn rather than after it.
4. **The balance sheet.** Base-case reserves run $2.92-3.03tn over the next three months with reserve management purchases at $10bn a month. That number is from news reports; the Dec 9 implementation note says only "when appropriate". The TGA is held near $910bn by our financing rule. The turn itself is about balance-sheet window dressing, not the reserve level: foreign banks report quarter-end snapshots and pull back from intermediation.
5. **Recent history.** Turn premia over the pre-turn baseline: Nov 30 +11.5bp (print +13bp), Oct 31 +6.5bp. Year-end 2025: +19.5bp (print +22bp). Since July 2025 the median month-end premium is +5bp, versus +1bp when ON RRP was the buffer. SRF take-up confirms it. The facility was used on only 8% of days since September, but took $41.7bn on Nov 30 (the 2026 high) and $74.6bn on Dec 31, 2025.

## What it means for turn pricing and front-end futures

- **Day count is the whole story for futures.** The Dec 31 fixing applies to Dec 31, Jan 1 (holiday), Jan 2 and Jan 3. In **SR1 Dec** it gets 1/31 of the weight: year-end cost 0.3bp, fair value 95.908. In **SR1 Jan** it gets 3/31 (Jan 1-3): year-end cost **0.9bp**, plus 0.4bp for the Jan 29 month-end (1.4bp of turns in all), fair value 95.830. In **SR3 Z6** (16 Dec-17 Mar) it gets 4/91: year-end cost **0.4bp**, plus 0.3bp for the Jan and Feb month-ends (0.7bp in all), fair value 95.816. The turn costs are measured against the median of the five business days before each turn (forecast premium +9.7bp at year-end). Each 10bp of year-end surprise moves SR1 Jan by about 1bp and SR3 Z6 by about 0.4bp.
- **GC term across the turn.** GC should be priced off TGCR, not SOFR. Compounding our median TGCR path from Dec 29 to Jan 5 gives fair 1-week value of about **IORB+2.6bp**. Our turn backtest (below) shows the model's fair value ran low on turns in the drained-RRP regime: by 2.8bp on average since July 2025, and by 9bp at year-end 2025. **The bias-adjusted fair value is about IORB+5.5 to +6.5bp (4.205-4.215%).**
- **TGCR vs SOFR.** We expect TGCR at only +5bp on the turn. The SOFR−TGCR gap (+5bp) is mostly the premium in FICC-cleared DVP and sponsored repo, where dealer balance sheet is the binding constraint, and that is where window dressing bites.

## Trade idea: lend 1-week GC across the turn at IORB+12bp or better

**Trade.** Offer cash in 1-week GC repo from Dec 29 to Jan 5 at **4.27% or higher (IORB+12bp)**, instead of rolling overnight at TGCR. This sits just above the 4.25% SRF minimum bid (IORB+10bp).
**Why.** The bias-adjusted fair value of the overnight roll is about IORB+6bp, so 4.27% is roughly fair + 6 on a corrected basis, or fair + 9.4 on the model's raw number. A 6bp edge over 7 days is about **$11.7k per $1bn**.
**Backtest** (65 month-ends since July 2021, `outputs/trade_backtest_summary.csv`). Lending at the model's fair value + X, against the realized overnight TGCR roll:

| X | Hit rate, all turns | Avg edge | Avg $ per $1bn | Hit rate since Jul 2025 (17 turns) | Avg edge since Jul 2025 |
|---|---|---|---|---|---|
| 0bp | 29% | −1.4bp | −$2.6k | 35% | −2.8bp |
| 3bp | 82% | +1.6bp | +$3.3k | 59% | +0.2bp |
| 6bp | 91% | +4.6bp | +$9.2k | 76% | +3.2bp |
| 10bp | 97% | +8.6bp | +$17.1k | 88% | +7.2bp |

The honest reading: **at fair value the trade loses**, because the model under-prices turns. **The edge comes from X, not from the model.** A no-model rule (last TGCR fixing + X) does almost as well (X=6: 89% hit, +4.3bp). There are no public historical term GC quotes, so we cannot tell whether a lend at fair + 10 would have been filled. Treat this as a disciplined way to offer term cash at a level that has rarely lost money, not as model alpha.
**Fill risk.** The hit rates assume we were filled every time, and we probably would not have been. A dealer with SRF access can borrow overnight at 4.25% on the turn, so its expected 1-week roll is about IORB+3 to +6bp. It pays IORB+12 for term only if it expects a worse turn than we do. Fills are therefore adversely selected, and the bid will be thin. On the five year-ends alone, lending at fair + 6 hit 3 of 5 times (avg +2.1bp), and the no-model rule hit 4 of 5.
**Risk.** The worst historical outcome at X=10 was −2bp (−$3.8k per $1bn). If Dec 31 TGCR prints at our 95th percentile (+30bp) and the other days print at the median, the roll averages about +17bp, and the 4.27% lend loses about 5bp, or $9.7k per $1bn. Do not chase it below IORB+10bp.

## What would make us wrong

- **Treasury holds more cash into year-end.** Examples: bigger bills or cash-management bills settling Dec 29-31, or a higher TGA target. Each extra $100bn of TGA is about 0.4pp of reserves/bank assets, or about 0.5bp on the curve. The bigger risk is that it lands in one day.
- **Window dressing worse than 2025.** The tail is fitted on only five SRF-era year-ends. A print above +40bp is outside what we would call likely, but it is not without precedent: the 99th-percentile print hit +55bp on 30 Sep 2024.
- **SRF behaviour.** Heavy use ($75bn last year-end) would cap the median print near the 4.25% minimum bid (+10bp). Stigma, or the facility's 1:30pm timing, would let the tail run past it.
- **The Fed adds reserves faster.** For example $40bn a month of RMPs, or year-end-specific operations. That would lower our median, mostly by trimming the right tail.
- **The model itself.** It beat naive rules out of sample by about 20% on turns, but its edge is in the distribution, not a point forecast. Its median error on turn dates was 4.1bp.

*Sources: NY Fed Markets API, NY Fed reserve demand elasticity, Treasury Fiscal Data (DTS, auctions, MSPD) and TreasuryDirect, FRED (H.4.1, H.8). Model, code and backtests: this repository. Not investment advice.*
