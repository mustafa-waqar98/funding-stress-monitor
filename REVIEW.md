# REVIEW.md: a cold read by a STIR desk hiring manager

Reviewed 2026-12-15 at commit `b15ef6d`. I read README, DESK_NOTE, RESULTS, the dashboard (`outputs/dashboard.html` and the PNGs), and spot-checked numbers against `outputs/*.csv`, `outputs/summary.json` and the code that makes them. `python3 -m pytest -q`: **29 passed in 2.1s**. No code was changed for this review.

**Verdict.** I would interview this person. The plumbing intuition is right, the out-of-sample discipline is better than most candidates', and the negative result on the trade is reported honestly. But the headline futures numbers are mislabeled. That is exactly the arithmetic a STIR interviewer checks first, so fix it before anyone sends this out.

---

## What impresses me

1. **The edge is framed the right way.** "Most of the drivers are on the calendar" is the correct thesis for front-end funding. The settlement engine (announced auctions exactly, a deficit-financing rule after that, MSPD maturities net of SOMA) is real desk work, not a toy.
2. **Look-ahead is taken seriously.** D6 spells out publication timing for every input: SOFR at t+1, DTS at 4pm t+1, H.8 lag, GDP lag. There is a `test_no_lookahead.py`, and the publication-date rule is tested against every SOFR date since 2018.
3. **Honest failures.** RESULTS has a "What failed" section: GBM lost, the scarcity feature didn't help, conformal made it worse, and the first year-end tail was +379bp. Best of all, **the turn trade is reported as "not model alpha"**, and the note compares it with a no-model rule. Most candidates would have hidden that.
4. **A frozen, checksummed forecast with a scoring script** (`forecasts/*.sha256`, `score_call.py`). This is a pre-registered call that can be graded on 5 Jan. That signals more about judgement than any backtest.
5. **Conventions are mostly right.** SR1 is an arithmetic average and SR3 is compounded. The Dec 31 fixing carries 4 calendar days (Thu to Sun) and 3/31 of SR1 Jan. The Z6 window is 16 Dec to 17 Mar (91 days). SRF minimum bid = IORB+10 = top of range. GC is priced off TGCR, not SOFR. The $/bn arithmetic (6bp × 7/360 × $1bn = $11.7k) checks out, and so does the +17bp stress roll.
6. **The dashboard titles are claims, not labels** ("The ON RRP buffer is gone, so every dollar into the TGA now comes out of reserves"). That is how a desk reads charts.

## What is confusing

- **"Research Notes 3"** in the README subtitle and PLAN.md means nothing to an outside reader.
- **Two slope numbers.** README and the KPI cards say the local slope is −1.3bp/pp. The dashboard chart title says "the 2-year fit says −2.5bp". Both are legitimate (full-sample curve vs rolling 2-year window), but nothing says which one to quote.
- **Two reserve levels.** The KPI card and desk note quote $3,018bn (daily estimate). The 11.4% ratio and the $171bn cushion use the weekly H.4.1 figure, $2,992bn. At $3,018bn the ratio is 11.5%. That is harmless, but someone will ask.
- **The "SOFR 99th-percentile print"** is described as "the 99th percentile of SOFR volume" (README, dashboard legend). It is the 99th percentile of the *volume-weighted rate distribution*. The current wording reads as a volume statistic.
- **Process files at the top level.** PLAN.md ("Four-hour autonomous build", "Subagents in parallel"), DECISIONS D9 ("Usage is tight: medium effort, at most 2 subagents"), RESULTS ("scope cut by the user at 19:17") and PROGRESS.md read as an agent's build log. A recruiter won't know what to make of them. RESUME.md holds CV bullets, and a reader may wonder why those are in a research repo.
- **Stale status.** RESULTS says LEARNING.md and the self-review were not done, but both now exist. PROGRESS says 27 tests; there are 29.
- **The README doesn't sell its best parts.** The frozen forecast, the trade backtest and LEARNING.md are not in the README or the repo map.

## Wrong conventions or numbers

1. **The futures "turn cost" is not the year-end turn (material).** README, DESK_NOTE and RESULTS say "*the turn* is worth 1.4bp in SR1 Jan and 0.7bp in SR3 Z6". In `run_all.futures_implications` the no-turn counterfactual flattens **every** forecast month-end in the window. Decomposed from `outputs/forecast.csv` (premium = q50 minus the median of the 5 prior business days):

   | Contract | Year-end (Dec 31, +9.7bp) | Jan 29 month-end (+4.5bp) | Feb 26 month-end (+4.9bp) | Total = reported |
   |---|---|---|---|---|
   | SR1 Dec | 1/31 → 0.31 | n/a | n/a | 0.31 |
   | SR1 Jan | 3/31 → **0.93** | 3/31 → 0.43 | n/a | 1.37 |
   | SR3 Z6 | 4/91 → **0.42** | 3/91 → 0.15 | 3/91 → 0.16 | 0.74 |

   The desk note's own sensitivity ("each 10bp of year-end surprise moves SR1 Jan by about 1bp") gives this away: a +10.5bp turn cannot be worth 1.4bp at 3/31. The fair values themselves (95.908 / 95.830 / 95.816) are fine; only the attribution is wrong.
2. **The tails are "calibrated" only loosely.** RESUME says "calibrated tails (1.9% exceedance of the 99th percentile)". That is nearly twice the nominal rate. Above the q95 it is 6.8% vs 5%; below the q01 it is 1.8%; for TGCR, 3.1% fell below the q01. The naive benchmarks are actually *better* calibrated at q99 (0.9%) while losing on pinball. Say "tails ~2x too thin at the 1%/99% level, close at 5%/95%".
3. **The "$170bn past the steep point" depends on the model choice.** From `summary.json`: at a −0.5bp/pp threshold the steep point is 13.6% (−$588bn). At −2.0 it is 10.45%, which puts us **$245bn above** the steep point. The time-drift fit gives −$409bn. The README mentions the threshold, but the desk note states $170bn as fact. Quote it as a range, or say "on the steep side under most specifications".
4. **The SOFR−TGCR gap is called "non-GC trades".** SOFR adds GCF and FICC DVP (cleared bilateral, including sponsored) to tri-party. The gap is mostly the DVP/sponsored balance-sheet premium, not "non-GC". Minor.

## Substance a desk would push on (not doc fixes)

- **Can the trade be filled?** The note offers 1-week GC at IORB+12 (4.27%). An SRF-eligible dealer can borrow overnight at 4.25% on the turn, and its expected roll is about IORB+3 to +6. A rational borrower pays 4.27% for the week only when they expect a much worse turn than you do. So fills are adversely selected, and the "hit rate" in the backtest is conditional on fills that would mostly not have happened. The note admits there are no term quotes. It should also make this SRF-ceiling argument itself.
- **The relevant subsample is n=5.** On year-ends the model at X=6 hit 3 of 5 times (avg +2.1bp), and the no-model rule hit 4 of 5. The 91% all-turns headline flatters a year-end trade.
- **The median under-prices turns** by about 3–4bp in the current regime (RESULTS). The live forecast inherits that bias. The desk note corrects for it in the trade but not in the +10bp headline call. Say which number is the call.
- **TGA rule vs constant bills.** At 5–10 days the financing rule ties constant bills ($58bn vs $57bn, $65bn vs $65bn). It earns its keep only at 20+ days.

---

## Top 5 fixes, ranked by impact on a recruiter

| # | Fix | Why it matters to a recruiter | Type | Done here? |
|---|---|---|---|---|
| 1 | **Relabel the futures turn cost.** Year-end alone: 0.3 / 0.9 / 0.4bp (SR1 Dec / SR1 Jan / SR3 Z6). All month-ends in the window: 0.3 / 1.4 / 0.7bp. | A STIR interviewer checks the day-count arithmetic first. A wrong headline number undoes the rest. | Docs | **Yes**: README, DESK_NOTE, RESULTS |
| 2 | **A 30-second README.** Give a TL;DR and "what to look at first", put the honest negative trade result and the frozen, checksummed call up top, drop "Research Notes 3", and complete the repo map. | Recruiters read the first screen. The best signals (a pre-registered call, honest failures) are currently buried. | Docs | **Yes** |
| 3 | **Stop overclaiming.** Replace "calibrated tails" with the actual exceedance rates, and give the steep-point cushion as a range across specifications. | Overclaiming is the fastest way to lose a quant interviewer. Understatement plus numbers wins. | Docs | **Yes**: README, RESUME, DESK_NOTE, RESULTS |
| 4 | **Decide how to present the build process.** PLAN/PROGRESS/D9/"scope cut by the user at 19:17" read as an agent log. Either own it in one plain line ("built with an AI coding assistant; design decisions and review are mine, see DECISIONS.md") or move the process files to `docs/process/`. Consider keeping RESUME.md out of the public repo. | An unexplained build log invites the question "who did this?" A stated, owned process answers it first. | Docs | **No**: your call. I only fixed the stale status lines (RESULTS "Not done", PROGRESS test count). |
| 5 | **Address fill realism in the trade section** with the SRF-ceiling argument and the n=5 year-end subsample. | Shows desk instinct. This is the first question a repo trader will ask. | Docs | **Yes**: one paragraph added to DESK_NOTE |

Also fixed (wording only): "99th percentile of SOFR volume" → "99th percentile of the volume-weighted SOFR rate distribution" in README and LEARNING; "non-GC" → DVP/sponsored in DESK_NOTE; a note on which slope and reserve figure is quoted.

**Not fixed, because they need code changes:**
- The dashboard legend says "Realized 99th pct of volume" (`src/viz/dashboard.py:240`).
- The dashboard has no year-end-only turn cost.
- `futures_implications` should report year-end and all-turn costs separately (`run_all.py:162`).
- The KPI card mixes the $3,018bn daily reserves with the weekly 11.4% ratio.
- The section-3 chart title lists "Dec 15" (the origin day) as a drain "ahead", and its "tax date" label overlaps the panel title.

All of these change only labels, but they require regenerating `outputs/`. Do that in a deliberate rerun, not by hand-editing HTML.
