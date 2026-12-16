# Treasury data sources (`src/data/treasury.py`)

Pulled and checked on 2026-12-15. Last DTS date available: 2026-12-14.

All amounts are converted to **billions of dollars** (`_bn` columns). The DTS reports
millions of dollars (Fiscal Data format `$1,000,000`). The auction data report dollars.

Fiscal Data base URL: `https://api.fiscaldata.treasury.gov/services/api/fiscal_service`.
No key. Paging uses `page[size]=10000` (the maximum) and `page[number]`. The brackets
must be URL-encoded (`page%5Bsize%5D`); `requests` does that for us. Missing values come
as the string `"null"`.

Cache files (in `data/raw/`, reused unless `refresh=True`):
`treasury_tga_daily.csv`, `treasury_dts_flows.csv`, `treasury_auctions.csv`,
`treasury_public_debt_transactions.csv`.

## 1. TGA balance: `fetch_tga_daily` (DTS Table I)

Endpoint: `/v1/accounting/dts/operating_cash_balance`.

Output index `date`. Columns `tga_close_bn`, `tga_open_bn`, `ttl_bn`, `dts_format`.

The table layout changed twice in the sample:

| `dts_format` | dates | `account_type` row | closing balance is in |
|---|---|---|---|
| `fra` | to 2021-09-30 | `Federal Reserve Account` | `close_today_bal` |
| `tga` | 2021-10-01 to 2022-04-15 | `Treasury General Account (TGA)` | `close_today_bal` |
| `tga_rows` | from 2022-04-18 | `Treasury General Account (TGA) Closing Balance` (plus Opening Balance, Total TGA Deposits, Total TGA Withdrawals rows) | `open_today_bal` (`close_today_bal` is `"null"`) |

- Supplementary Financing Program and Short-Term Cash Investments rows appear to
  2022-04-15. They are zero throughout the sample and are not used.
- **TT&L:** the `Tax and Loan Note Accounts (Table V)` row last appears on 2012-09-28,
  with a balance of 0 since the program was wound down. So `ttl_bn` is NaN for every
  date from 2018. The column is kept so the function still works for earlier start dates.
- **Continuity:** opening balance(t) equals closing balance(t-1) on every day from
  2018-01-02 to 2026-12-14, including across both layout changes. So the layout changes
  cause no jumps.
- **H.4.1 cross-check:** `tga_close_bn` on Wednesdays matches FRED `WDTGAL` (H.4.1
  TGA, Wednesday level, $mn) **exactly on all 459 Wednesdays** from 2018 to 2026-12-09.
  For example, 2019-09-18 = 303.057, 2022-04-20 = 907.526, 2025-04-16 = 638.783 and
  2026-12-09 = 823.025. Note that FRED `WTREGEN` is the **week average**, not the
  Wednesday level. A 7-day calendar average of the DTS series (weekends carry
  Friday's balance) matches `WTREGEN` to within $1mn.
- 2026-12-11 closing balance = 811.439bn. The latest value is 2026-12-14 = 847.773bn.

## 2. Daily flows: `fetch_dts_flows` (DTS Table II + Table IV)

Endpoints: `/v1/accounting/dts/deposits_withdrawals_operating_cash` (Table II) and
`/v1/accounting/dts/federal_tax_deposits` (Table IV, old layout only). All flows use
the "Today" amounts (`transaction_today_amt`, `tax_deposit_today_amt`).

**Totals.** Explicit total rows (`account_type` = `Treasury General Account Total
Deposits` / `... Total Withdrawals`, with a null category) only exist from 2022-04-18.
Before that we sum every line item in the main account (`Federal Reserve Account`, later
`Treasury General Account (TGA)`). We exclude the `Short-Term Cash Investments` account
and the `Sub-Total Deposits/Withdrawals` rows, which exist from 2022-04-18 to 2023-09-29
and would double count. Where both exist, the item sum matches the explicit total to
within $9mn (rounding).

Quirk: on 2020-08-14 nine withdrawal rows have `account_type = "Other Withdrawals"`
(a labelling slip in the source). They are needed for that day to add up, so they
are kept. On 2021-01-08 total withdrawals are negative (-1.3bn) in the source. The
TGA identity still holds on that day, so the value is left as reported.

**Category names over time:**

| series | 2018-01-02 to 2023-02-13 | from 2023-02-14 |
|---|---|---|
| `debt_cash_issues_bn` | `Public Debt Cash Issues (Table III-B)` (renamed `(Table IIIB)` from 2022-09-12) | `Public Debt Cash Issues (Table IIIB)` |
| `debt_cash_redemptions_bn` | `Public Debt Cash Redemp. (Table III-B)` (`(Table IIIB)` from 2022-09-12) | `Public Debt Cash Redemp. (Table IIIB)` |
| `withheld_taxes_bn` | Table IV `Withheld Income and Employment Taxes` | Table II `Taxes - Withheld Individual/FICA` |
| `corporate_taxes_bn` | Table IV `Corporation Income Taxes` | Table II `Taxes - Corporate Income` |
| `individual_nonwithheld_taxes_bn` | Table IV `Individual Income Taxes` + Table II `Individual Income and Employment Taxes, Not Withheld` | Table II `Taxes - Non Withheld Ind/SECA Electronic` + `... Other` |

Before 2023-02-14, Table II had one line for all electronic tax deposits, `Cash FTD's
Received (Table IV)`, and Table IV split it by tax type. Table IV is gross of a small
"Inter-agency Transfers" line (usually under $1bn a day), so the old-layout withheld
and corporate series are a little larger than the cash actually received. In the new
layout, Table IV became "Inter-agency Tax Transfers" (`/v1/accounting/dts/inter_agency_tax_transfers`),
and the Table II tax lines are cash only. Monthly totals look continuous across
2023-02-14.

Other renames in Table II that we don't use but that show the pattern: `Customs and
Certain Excise Taxes` became `DHS - Customs and Certain Excise Taxes` (2020-05-11) and
then `DHS - Customs Duties, Taxes, and Fees` (2025-11-10). `Commodity Credit Corporation
programs` became `USDA - Commodity Credit Corporation` (2020-11-16). `IRS Tax Refunds
Individual/Business (EFT)` became `Taxes - Individual/Business Tax Refunds (EFT)`
(2023-02-14).

`primary_flow_bn = (total_deposits_bn - debt_cash_issues_bn) - (total_withdrawals_bn - debt_cash_redemptions_bn)`.

**TGA identity** `TGA(t) - TGA(t-1) = total_deposits - total_withdrawals`, checked
with `tga_identity_residual()`. Over 2,246 days the residual has mean 0.000bn,
std 0.0019bn and max |resid| 0.009bn ($9mn). That is pure rounding: zero days have
|resid| > 0.02bn, and every layout passes.

Tax-day spot checks ($bn: withheld / corporate / individual non-withheld):
2019-04-15 19.5 / 30.4 / 40.7. 2019-09-16 28.6 / 34.7 / 11.4. 2022-04-18 41.7 / 22.9 / 97.9.
2024-04-15 30.9 / 63.5 / 91.3. 2025-04-15 9.4 / 64.6 / 107.7. 2026-04-15 15.0 / 40.0 / 113.4.
Withheld taxes follow the payroll calendar, so they are not especially large on the
April and September tax days.

## 3. Auctions: `fetch_auctions`

Primary endpoint: `/v1/accounting/od/auctions_query`, filtered to `auction_date >= 2015-01-01`.
The amount fields (`offering_amt`, `total_accepted`, `soma_accepted`, `soma_holdings`)
are in dollars. `total_accepted` includes SOMA add-ons. Flags: `reopening`,
`cash_management_bill_cmb`, `inflation_index_security` (TIPS) and `floating_rate` (FRN).

**Problem: the dataset lags.** On 2026-12-15 its newest records were the auctions of
2026-10-19 to 2026-10-22 (record_date up to 2026-10-30). Those records had offering
amounts but no results, and nothing after them was listed. So the dataset does
include announced auctions before results, but it stopped updating about 8 weeks ago.

**Alternative used:** TreasuryDirect `https://www.treasurydirect.gov/TA_WS/securities/search?startDate=..&endDate=..&dateFieldName=announcementDate&format=json`
(no key). We query it month by month from 30 days before the last Fiscal Data
announcement to the end of next month. Field mapping:
- `competitiveAuctionCloseDate` → auction date
- `grandTotalParAwarded` → total accepted
- `somaNoncompetitiveParAwarded` → SOMA accepted
- `somaHoldings`, `offeringAmount`
- `highRate` → discount rate
- `investmentRate`, `highYield`, `interestRate`, `highDiscountMargin`, `bidToCoverRatio`
- `type` gives TIPS/FRN/CMB

On the 179 auctions in both sources (May to Oct 2026), every amount, rate and date
agrees exactly.

Merge rule on (cusip, auction_date): keep the Fiscal Data row if it has results.
Otherwise use the TreasuryDirect row. The `source` column records which one was used.
`status` is `announced` if `total_accepted_bn` is NaN, otherwise `auctioned`.

The result on 2026-12-15 has 4,485 auctions: 4,409 from Fiscal Data (2015-01-05 to
2026-10-15) and 76 from TreasuryDirect (2026-10-19 to 2026-12-17). Three are
announced but not yet held: the 17-week bill auctioned 2026-12-16 ($75bn) and the
4-week ($100bn) and 8-week ($95bn) bills auctioned 2026-12-17, all issuing 2026-12-22.
Treasury only announces bills a few days ahead, so the "announced" set is always small.

**`/v1/accounting/od/upcoming_auctions`** (see `fetch_upcoming_auctions_fiscaldata()`, not
cached) has 101 rows. Its newest `record_date` is 2026-10-16 (auction dates to
2026-10-29), and many rows have a null `offering_amt` because they are tentative
schedule entries. It has the same lag as auctions_query and adds nothing that
TreasuryDirect doesn't already give, so `fetch_auctions` does not use it.

## 4. Public debt transactions: `fetch_public_debt_transactions` (DTS Table IIIA)

Endpoint: `/v1/accounting/dts/public_debt_transactions`. The output is tidy, with
columns `date, transaction_type, security_market, security_type, security_type_desc,
amount_bn`, 2018-01-02 to 2026-12-14, and about 24 rows a day.

Security types:
- Marketable: Bills (`Regular Series` / `Cash Management Series` on the issue side),
  Notes, Bonds, Federal Financing Bank, Inflation-Protected Securities Increment
- Nonmarketable: Government Account Series, State and Local Series, Savings
  Securities, Domestic/Foreign Series, Other, and Hope Bonds (to 2022-09-09)

Caveats:
- Table IIIA is at **face value**, not cash. Table IIIB (`/v1/accounting/dts/adjustment_public_debt_transactions_cash_basis`)
  adjusts for discounts and premiums, Government Account Series and accruals to get
  the cash figures used in Table II. TIPS and FRNs are inside Notes/Bonds.
- Government Account Series (intragovernmental) and the inflation increment are
  non-cash.
- Small negative values (e.g. bills issues -0.007 on 2026-12-14) are corrections in
  the source.

`bill_coupon_net_issuance(pdt)` gives daily marketable bills vs coupons (notes + bonds)
issued, redeemed and net, at face value.

## Failures and workarounds

- Fiscal Data `auctions_query` and `upcoming_auctions` are stale (no data after
  mid-October 2026). We top up from TreasuryDirect. If TreasuryDirect fails, the
  function prints a warning and returns Fiscal Data only.
- No other endpoint failed.
- FRED's keyless CSV download needed a retry. The first try with a custom
  User-Agent got no response, and a plain retry worked. It was used only for the
  one-off cross-check.
