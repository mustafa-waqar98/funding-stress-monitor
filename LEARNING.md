# LEARNING.md: how this project works, piece by piece

Written for note-taking by hand. Each section starts with a one-line summary, keeps formulas in plain text, and ends with 3 multiple-choice questions. Answers are at the bottom.

---

## 1. Reserves, the TGA and the ON RRP: the plumbing

**One line: reserves are what is left of the Fed's balance sheet after cash, the Treasury's account and the ON RRP take their share.**

- Banks keep **reserves** in accounts at the Fed. Reserves are the only money banks use to pay each other.
- The Fed's balance sheet must balance:
  `Fed assets = currency + TGA + ON RRP + reserves + other`
- Rearranged:
  `reserves = Fed assets − currency − TGA − ON RRP − other`
- **TGA** = Treasury General Account, the government's checking account at the Fed. When taxes are paid or new debt is sold, money leaves bank deposits and enters the TGA, so reserves fall.
- **ON RRP** = overnight reverse repo facility. Money funds lend cash to the Fed overnight. Cash parked there is not reserves either.
- The key 2022-2025 story: when Treasury sold bills, money funds paid for them by pulling cash **out of the ON RRP**. ON RRP went down, TGA went up, and **reserves did not move**. Today the ON RRP is about $0 (it was $2.5tn), so every TGA increase now comes out of reserves.
- In code: `src/balance_sheet/identity.py` (`decompose`, `change_attribution`).

Q1.1 Treasury collects $100bn of corporate taxes and the ON RRP is empty. Reserves:
 a) rise $100bn  b) fall $100bn  c) do not change  d) fall $50bn
Q1.2 A money fund moves $50bn from the ON RRP into newly issued T-bills. Reserves:
 a) fall $50bn  b) rise $50bn  c) do not change  d) depend on IORB
Q1.3 The Fed buys $10bn of T-bills from a dealer. Reserves:
 a) fall $10bn  b) rise $10bn  c) do not change  d) rise only if the TGA falls

---

## 2. Why Treasury settlements drain cash

**One line: on a settlement day, buyers of new Treasuries pay cash into the TGA, and only maturing securities give some back.**

- `net settlement = cash paid for new securities − cash repaid on maturing securities`
- Positive net settlement means money leaves banks and enters the TGA: reserves fall.
- Dealers buy much of the new supply and **finance it in repo**, so demand for repo cash jumps on the same day. Rates go up.
- The big days are the **15th** (3y, 10y, 30y notes and bonds) and the **last day of the month** (2y, 5y, 7y notes and 2y floaters). Month-end settlement and month-end balance-sheet effects pile up on the same day.
- Bills are sold at a discount: `cash raised = face × (1 − rate × days / 360)`.
- The Fed's own maturing holdings (SOMA) are rolled into new securities "as add-ons". No cash from the public is involved, so they are subtracted.
- In code: `src/calendar/settlement.py`.

Q2.1 Treasury settles $250bn of new notes while $150bn of notes mature (all held by the public). Net drain:
 a) $400bn  b) $250bn  c) $100bn  d) $0
Q2.2 Why are month-end settlements especially painful?
 a) IORB changes at month-end  b) they coincide with balance-sheet window dressing  c) the Fed closes the SRF  d) bills cannot mature at month-end
Q2.3 The Fed holds $20bn of a $100bn note that matures. The cash repaid to the public is:
 a) $100bn  b) $120bn  c) $80bn  d) $20bn

---

## 3. Why banks window-dress at quarter-ends

**One line: some banks are measured on their quarter-end balance sheet, so they shrink it on those days and repo gets expensive.**

- Many foreign banks report leverage ratios and capital surcharge (G-SIB) measures from **quarter-end snapshots**, not averages.
- Repo intermediation (borrowing cash from a money fund, lending it to a hedge fund) inflates the balance sheet. On quarter-end days banks do less of it.
- Fewer intermediaries means the same cash demand meets less supply, so the rate goes up. Year-end is the worst, because G-SIB scores use year-end data.
- The "turn premium" is measured in this project as:
  `premium = spread on the turn − median spread over the 10 business days ending 3 days before`
- In code: `src/turns/premia.py`.

Q3.1 Why is year-end usually worse than other quarter-ends?
 a) Treasury pays no coupons in December  b) annual G-SIB scores use year-end balance sheets  c) the ON RRP closes  d) SOFR is not published on Dec 31
Q3.2 The turn premium compares the turn's spread with:
 a) last year's turn  b) IORB  c) the median of the days just before the turn  d) the SRF rate
Q3.3 During 2021-2025 turn premia were small mainly because:
 a) the ON RRP absorbed money funds' cash, giving plenty of slack  b) the Fed banned window dressing  c) IORB was zero  d) Treasury stopped issuing at month-end

---

## 4. Administered rates: IORB, ON RRP and the SRF

**One line: the Fed fences overnight rates in with a floor (ON RRP), a magnet (IORB) and a soft ceiling (SRF).**

- Today (from 10 Dec 2026): target range 4.00-4.25%, **IORB 4.15%**, **ON RRP 4.00%**, **SRF minimum bid 4.25%**.
- **IORB** (interest on reserve balances): banks earn it on reserves, so they rarely lend cash below it. All our spreads are measured against it.
- **ON RRP** rate: a floor for money funds, which can always earn it at the Fed.
- **SRF** (Standing Repo Facility, since July 2021): eligible banks and dealers can borrow overnight from the Fed against Treasuries at 4.25%. It caps repo rates for those who use it. Usage spikes on turns: $74.6bn on 31 Dec 2025.
- Why SOFR can still print above the SRF rate: not everyone has access, there is stigma, and the timing doesn't fit everyone.
- In code: policy settings are documented in `DECISIONS.md` D4. The SRF era matters for tails (D15).

Q4.1 IORB is 4.15% and SOFR prints 4.25%. The spread is:
 a) −10bp  b) +10bp  c) +25bp  d) 0bp
Q4.2 Which facility acts as a soft ceiling on repo rates?
 a) ON RRP  b) IORB  c) SRF  d) TGA
Q4.3 Why were the forecast tails estimated only on post-July-2021 data?
 a) older data is missing  b) the SRF changed how high repo rates can go  c) SOFR started in 2021  d) IORB did not exist before

---

## 5. The rates: SOFR, TGCR, BGCR, EFFR and their percentiles

**One line: SOFR is the broad repo rate, TGCR is the plain GC repo rate, and the percentiles show who is paying up.**

- **TGCR**: tri-party general collateral repo (the cleanest cash-for-Treasuries rate).
- **BGCR**: TGCR plus GCF (cleared) repo.
- **SOFR**: BGCR plus cleared bilateral repo (FICC DVP), so it includes dealers' more specialized trades. It is usually at or above TGCR.
- **EFFR**: unsecured fed funds, now a thin market (mostly Home Loan Banks lending to foreign banks).
- Each rate is a **volume-weighted median**, published with the 1st, 25th, 75th and 99th percentiles of the volume-weighted rate distribution. The 99th percentile shows the most expensive 1% of trades: the stressed borrowers.
- **Timing:** the rate for day t is published at 8:00 ET on t+1 (EFFR at 9:00). SOFR can be revised that morning if an error is above 1bp. So at the close of day t, day t's fixing is **not known yet**.

Q5.1 Which rate includes cleared bilateral (DVP) repo?
 a) TGCR  b) BGCR  c) SOFR  d) EFFR
Q5.2 At 5pm on Dec 31, which SOFR fixing is the latest one known?
 a) Dec 31  b) Dec 30  c) Jan 4  d) Dec 29
Q5.3 The 99th percentile of the SOFR rate distribution is useful because it:
 a) is the official rate  b) shows the price paid by the most stretched borrowers  c) never moves  d) equals the SRF rate

---

## 6. ACT/360 and SOFR futures

**One line: money-market interest is rate × days / 360, and a Friday or holiday fixing counts for every day until the next business day.**

- Simple interest: `interest = notional × rate × days / 360`. $1bn at 4.15% for one day = $115,278.
- A fixing applies until the next business day. The Dec 31, 2026 fixing (Thursday) applies for **4 days**: Dec 31, Jan 1 (holiday), and Jan 2-3 (the weekend).
- **SR1** (1-month SOFR future): `price = 100 − average`, with `average = sum(rate_i × days_i) / days in month`.
- **SR3** (3-month SOFR future): `price = 100 − R`, with `R = [ product(1 + rate_i × days_i / 360) − 1 ] × 360 / total days`, over IMM date to IMM date.
- The turn's weight is `days the turn rate applies / days in the period`. The Dec 31 fixing has weight 1/31 in SR1 December (only Dec 31 is in December), **3/31 in SR1 January** (Jan 1-3), and 4/91 in SR3 Dec-26.
- In code: `src/turns/act360.py`; tests in `tests/test_act360.py`.

Q6.1 A 20bp turn on Dec 31 moves SR1 January by about:
 a) 0.6bp  b) 1.9bp  c) 20bp  d) 0bp
Q6.2 Which uses compounding?
 a) SR1  b) SR3  c) both  d) neither
Q6.3 How many days does the Thursday 31 Dec 2026 fixing accrue?
 a) 1  b) 2  c) 3  d) 4

---

## 7. Module `src/data`: getting the numbers

**One line: three fetchers download public data, cache it, and `build.py` joins everything into one daily table.**

- `nyfed.py`: reference rates with percentiles and volumes, ON RRP and repo (SRF) operations, SOMA holdings by CUSIP.
- `treasury.py`: the Daily Treasury Statement (TGA, taxes, debt issues and redemptions), auctions since 1990 (topped up from TreasuryDirect when Fiscal Data lags), and the MSPD (debt outstanding by CUSIP).
- `fred.py`: H.4.1 balance sheet, IORB, ON RRP rate, bank assets, GDP, and the NY Fed's reserve demand elasticity. It uses the API key if valid, otherwise FRED's keyless CSV.
- `build.py`: makes `data/processed/daily.parquet`. It computes spreads in bp and a daily reserves estimate:
  `reserves(t) ≈ reserves(last Wednesday) − [TGA(t) − TGA(Wed)] − [ON RRP(t) − ON RRP(Wed)]`
- **Pitfalls:** units ($mn vs $bn, percent vs bp); table formats that changed over time (the DTS changed twice); days with EFFR but no SOFR (Good Friday), which must be forward-filled, not set to zero.

Q7.1 Why is reserves estimated daily instead of read directly?
 a) the H.4.1 only reports Wednesday levels and weekly averages  b) reserves are secret  c) FRED is daily  d) reserves never change
Q7.2 A Good Friday row has no ON RRP operation. The right fill is:
 a) zero  b) the previous day's balance  c) the average  d) delete the year
Q7.3 Where do outstanding amounts by CUSIP come from?
 a) FRED  b) the MSPD  c) SOFR percentiles  d) the H.8

---

## 8. Module `src/calendar`: the edge

**One line: every future business day gets tags (turn, tax date, MBS day, settlement size) that are known in advance.**

- `business_days.py`: weekdays minus bond-market holidays.
  - A Sunday holiday moves to Monday.
  - A Saturday holiday moves to Friday, except New Year's Day and Veterans Day.
  - Good Friday is closed.
  - The rule reproduces every SOFR publication date since 2018 (one exception: the 2018-12-05 day of mourning).
- `events.py`: month-, quarter- and year-end flags; days to month-end; tax dates (the 15th of Apr, Jun, Sep, Dec for corporates; Jan, Apr, Jun, Sep for individuals); MBS payment days (the 25th and 20th) and the "GSE window" (18th-24th), when Fannie and Freddie cash sits in repo.
- `settlement.py`: net Treasury settlement for each day ahead.
  - announced auctions: exact amounts;
  - later auctions: rolled forward on their usual cadence;
  - maturities: from the MSPD minus the Fed's SOMA holdings.
- **Pitfalls:** a holiday roll (Thursday to Friday) must not shift later bill dates; a month-end issue rolled to the 1st belongs to the previous month.

Q8.1 When Jan 1 falls on a Saturday, is Dec 31 a bond-market business day?
 a) yes  b) no  c) only for bills  d) only for SOFR
Q8.2 The "GSE window" matters because:
 a) GSE cash is in the repo market before the MBS payment on the 25th, softening rates  b) GSEs borrow from the SRF  c) taxes are due  d) the Fed buys MBS
Q8.3 For an unannounced future 13-week bill auction, the code assumes:
 a) zero issuance  b) the usual weekly cadence and the latest size, adjusted by the financing rule  c) the size from 2019  d) it matches the deficit exactly every day

---

## 9. Module `src/balance_sheet`: projecting the TGA and reserves

**One line: project the TGA from the settlement calendar plus tax and spending patterns, then reserves follow from the identity.**

- `TGA(T) = TGA(t) + sum over days of [ net debt settlement + primary flow ]`
- **Primary flow** = taxes in minus spending out, excluding debt. It is forecast with a regression on calendar dummies (day of month, tax days, month), trained on the 3 years before the forecast date.
- **Financing rule:** Treasury funds its deficit mostly with bills. Past the announced auctions, each projected bill day absorbs the projected flows since the last bill day. Without this, the projection was off by −$245bn after 40 days.
- `reserves(T) = reserves(t) − ΔTGA − ΔON RRP + Fed purchases − currency growth`
- Assumptions: ON RRP stays about zero; RMPs add $10bn a month (scenarios $0 and $40bn); currency grows at its 1-year trend.
- **Validation** (`validate.py`): from 43 monthly start dates, project 60 days ahead using only information known at the time, and compare with the actual TGA. The model beats "no change" up to 40 days.

Q9.1 Without the financing rule, the TGA projection was biased because:
 a) taxes were ignored  b) bill auction sizes grow to fund the deficit, and holding them constant misses that  c) IORB changed  d) the DTS is wrong
Q9.2 If the TGA is projected to rise $80bn and nothing else changes, reserves:
 a) rise $80bn  b) fall $80bn  c) stay flat  d) fall $160bn
Q9.3 A fair out-of-sample test of the TGA projection uses:
 a) auctions announced after the forecast date  b) only information known at the forecast date  c) the realized TGA  d) next month's DTS

---

## 10. Module `src/demand_curve`: how scarce are reserves?

**One line: when reserves fall below a threshold, overnight rates rise faster and faster above IORB, and the code finds where that bend is.**

- x = reserves / commercial bank assets, in %. Scaling by bank size makes 2019 and 2026 comparable.
- Curve: `spread = a + b × exp(−c × x)`, with an optional time drift: `x − shift × years since 2019`.
- Slope: `d spread / d x = −b × c × exp(−c × x)`. This is the bp change for 1pp more reserves.
- **Steep point**: where the slope reaches −1bp per pp. Today it is 12.0% vs 11.4% actual, so we are about $170bn past it.
- Compared with the NY Fed's real-time elasticity (−0.33bp per pp, 16 Nov 2026), which is milder.
- **Pitfalls:** administered-rate changes (the ON RRP floor) move SOFR's level for reasons unrelated to reserves, so the headline curve uses EFFR. The steepness threshold is a judgment call. Weekly public data is noisier than the NY Fed's confidential daily data.

Q10.1 Why divide reserves by bank assets?
 a) to make the numbers smaller  b) a bigger banking system needs more reserves for the same comfort  c) FRED requires it  d) to convert to bp
Q10.2 A slope of −1.3bp per pp means draining reserves worth 1% of bank assets raises the spread by about:
 a) 0.13bp  b) 1.3bp  c) 13bp  d) 0bp
Q10.3 Why use EFFR−IORB for the headline curve?
 a) it is the NY Fed's measure and less distorted by the ON RRP floor  b) it has the most volume  c) it is published first  d) it never spikes

---

## 11. Module `src/forecast`: quantile regression without cheating

**One line: predict the whole distribution of the spread on each future day, using only what was known when the forecast was made.**

- **Features** (`features.py`):
  - the target date's calendar flags;
  - the last published spread and its 10-day typical level;
  - the last month-end and quarter-end premia;
  - ON RRP and SRF usage;
  - the horizon h.
- **No look-ahead:** the row for forecast date t only uses SOFR up to t−1, the TGA up to t−1, and H.4.1 data published by Thursday 4:30pm. The test scrambles every future value and checks that the features do not change.
- **Quantile regression** fits a separate line for each percentile (1st, 5th, ..., 99th). It minimizes the **pinball loss**:
  `loss = q × (y − forecast) if y ≥ forecast, else (1 − q) × (forecast − y)`
- **Benchmarks:** last value; same day last month; last comparable turn. Each gets error bands from its own past errors.
- **Backtest:** an expanding window with quarterly refits. Each refit trains only on targets realized before that date.
- **Calibration:** if the 99th-percentile forecast is good, about 1% of outcomes land above it. Raw tails missed 4.6%; after widening, 1.9%.
- **Pitfalls:**
  - Gradient boosting lost.
  - A conformal shift made things worse.
  - One bad year (2018) blew up the year-end tail, so tails are now fitted on the SRF era.

Q11.1 For the 99th percentile (q = 0.99), which miss is penalized more?
 a) outcome above the forecast  b) outcome below the forecast  c) both equally  d) neither
Q11.2 A forecast made at the close of Dec 15 may use:
 a) the Dec 15 SOFR fixing  b) the Dec 14 SOFR fixing  c) the Dec 16 TGA  d) next week's auctions not yet announced
Q11.3 Out of sample, 5% of outcomes landed above the 99th percentile forecast. The tails are:
 a) too wide  b) too narrow  c) perfect  d) irrelevant

---

## 12. Module `src/turns`: premia, futures and the trade

**One line: measure past turn premia, turn the forecast into futures and term-repo fair values, and test the trade honestly.**

- `premia.py`: turn premia by regime. Median month-end premium: +7.7bp in 2018-19, +1bp in the ON RRP buffer years, +5bp since July 2025.
- `act360.py`: the formulas from Section 6.
- `trade_backtest.py`: lend 1-week GC across each turn at the model's fair value + X, versus rolling overnight.
  - `edge (bp) = term rate − compounded overnight rate`
  - `$ per $1bn = edge / 10,000 × days / 360 × 1,000,000,000`
- **Result:** at X = 0 the trade loses (29% hit rate), because the model under-prices turns. The wins at higher X come from X itself, and a no-model rule does almost as well. Honest conclusion: it is a sensible offer level, not model alpha.

Q12.1 A term lend beats the overnight roll by 6bp for 7 days on $1bn. Profit is about:
 a) $1,167  b) $11,667  c) $116,667  d) $60,000
Q12.2 Why can't the backtest prove the trade would have been filled?
 a) there are no public historical term GC quotes  b) SOFR is revised  c) the SRF is secret  d) ACT/360 is unknown
Q12.3 The model's median under-priced turns in 2025. The fix in the desk note was:
 a) ignore it  b) add the measured bias back to the fair value  c) use SOFR for GC  d) set X = 0

---

## 13. Running it: `run_all.py`, `update.py`, `score_call.py`, the dashboard

**One line: one command rebuilds everything; another scores the year-end call against a frozen forecast.**

- `python3 run_all.py`: data → calendar → balance sheet → demand curve → backtest → live forecast → turn trade → dashboard (`outputs/dashboard.html`).
- `python3 update.py`: the daily refresh. It re-downloads everything and reuses the last backtest.
- `score_call.py`: run on Jan 5. It checks the frozen forecast's checksum, downloads the actual prints, and writes `CALL_RESULT.md` with the percentile each print landed in.
- `src/viz/dashboard.py`: six charts in story order, each title stating the takeaway; one y-axis per chart.
- **Pitfalls:**
  - Never edit the frozen forecast after the fact.
  - Rerun from a clean clone to prove it reproduces.
  - Check that the numbers in the documents match `outputs/`.

Q13.1 Why is the forecast file frozen with a checksum?
 a) to save space  b) so nobody can quietly edit the forecast after seeing the outcome  c) GitHub needs it  d) speed
Q13.2 A print above the forecast's 99th percentile is reported as:
 a) 99  b) ">99"  c) an error  d) 100
Q13.3 Which command should run each morning after 9:00 ET?
 a) `python3 update.py`  b) `pytest`  c) `score_call.py`  d) none

---

## Answers

1.1 b · 1.2 c · 1.3 b
2.1 c · 2.2 b · 2.3 c
3.1 b · 3.2 c · 3.3 a
4.1 b · 4.2 c · 4.3 b
5.1 c · 5.2 b · 5.3 b
6.1 b (20 × 3/31 ≈ 1.9) · 6.2 b · 6.3 d
7.1 a · 7.2 b · 7.3 b
8.1 a · 8.2 a · 8.3 b
9.1 b · 9.2 b · 9.3 b
10.1 b · 10.2 b · 10.3 a
11.1 a · 11.2 b · 11.3 b
12.1 b (6 / 10,000 × 7 / 360 × 1bn = $11,667) · 12.2 a · 12.3 b
13.1 b · 13.2 b · 13.3 a
