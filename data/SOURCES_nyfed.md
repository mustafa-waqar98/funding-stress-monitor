# NY Fed Markets API sources

Code: `src/data/nyfed.py`. Base URL: https://markets.newyorkfed.org/api (no key). Cached CSVs go to `data/raw/`. Last full download: 2026-12-15.

| Table | Endpoint | Cache file | Range |
|---|---|---|---|
| Reference rates (SOFR, TGCR, BGCR, EFFR) | `/rates/secured/{sofr,tgcr,bgcr}/search.json`, `/rates/unsecured/effr/search.json` (`startDate`, `endDate`), fetched one year at a time. Fallback: `/rates/all/search.json` | `nyfed_reference_rates.csv` | EFFR 2018-01-02, SOFR/TGCR/BGCR 2018-04-02, both to 2026-12-14 |
| ON RRP operations | `/rp/results/search.json`, one year at a time, filtered to `operationType == "Reverse Repo"`. Fallback: `/rp/reverserepo/propositions/search.json` (amounts only) | `nyfed_rrp_operations.csv` | 2018-01-02 to 2026-12-15 |
| Repo operations (2019-20 ops, SRF) | same `/rp/results/search.json`, filtered to `operationType == "Repo"`. Fallback: same endpoint with `operationTypes=repo` | `nyfed_repo_operations.csv` | 2018-05-09 to 2026-12-15 |
| SOMA Treasury holdings by CUSIP | `/soma/asofdates/list.json`, then `/soma/tsy/get/asof/{date}.json`. Fallbacks: `/soma/asofdates/latest.json`, `/soma/tsy/get/all/asof/{date}.json` | `nyfed_soma_tsy_{asof}.csv` | latest as-of date 2026-12-09 |

## Units
- Rates are in percent.
- Amounts are in $ billions (columns end in `_bn`). The API gives reference-rate volumes in whole $bn and operation amounts in dollars.
- SOMA `par_value` is in dollars. `par_value_bn` is the same amount in $bn.

## Timing
- SOFR/TGCR/BGCR for day t come out about 8:00 ET on t+1. They can be revised once, about 2:30 pm ET the same day, if the error is more than 1bp.
- EFFR comes out about 9:00 ET on t+1.
- ON RRP results come out about 1:15 pm ET on the day of the operation.
- SRF results come out at 8:30 ET for the morning operation (regular since 2025) and 1:45 pm ET for the afternoon one.
- The operations tables include today's results as soon as they are out, so they can be one day ahead of the rates table.

## Quirks
- Missing numbers come back as `""` or `"NA"` and are stored as NaN. For example, SOFR/TGCR/BGCR percentiles on 2019-05-31 and 2021-08-05 are "NA" (footnoteId 2).
- `revisionIndicator` is blank for every observation, so `sofr_revised` is all False (NA before 2018-04-02).
- Small value exercises and a few term RRP tests (2018-2019) give some days more than one RRP operation. Overnight amounts are summed. Term RRP amounts are in `rrp_term_accepted_bn` and flagged by `rrp_has_term_op`. The counterparty count and award rate come from the latest operation of the day, which is the regular 1:15 pm one.
- The API leaves out the ON RRP award rate on days when nothing was accepted (73 days in 2019-2021).
- The RRP split by counterparty type (mmf/gse/bank/pd) is missing from 2026-11-02 onward, in both the results and propositions endpoints. Those values are NaN and none were made up.
- Repo results before Sep 2021 have no minimum bid rate, so `repo_min_bid_rate` is NaN for those dates. From Dec 2025 the SRF is full allotment, and its fixed offering rate is used as the minimum bid rate.
- Repo operations are dated by operation date, including forward-settling term operations. "am" means the operation closed before noon ET.
- SOMA as-of dates are usually Wednesdays, but in holiday weeks they fall on Tuesday (e.g. 2026-11-10). A date that is not an as-of date returns an empty list, so the code uses the latest as-of date on or before the date requested.
- One request covers the whole history for every endpoint we tested, but the code still fetches one year at a time to be safe. No endpoint failed and no fallback was needed.
