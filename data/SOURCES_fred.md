# FRED and NY Fed RDE sources

Code: `src/data/fred.py`. Raw caches: `data/raw/fred_{SERIES_ID}.csv` (date, value in FRED's own units) and `data/raw/nyfed_rde.csv`. Downloaded 2026-12-15.

Access: FRED API `series/observations` (`file_type=json`, default realtime settings, so the **latest vintage**). If there is no valid key or the API fails, the code falls back to the keyless `fredgraph.csv?id=SERIES` file. Both paths were tested and give the same values for WRESBAL. Error messages have the key removed.

Note on the key: the `FRED_API_KEY` environment variable in this shell holds a malformed value (not 32 lower-case alphanumeric characters). `config.fred_api_key()` reads that variable first. `fred._api_key()` checks the format, and if it is wrong, reads the key from `.env` instead.

## Series

All dollar amounts are converted to **$ billions**, and those column names end in `_bn`. H.4.1 items come in $ millions and are multiplied by 0.001. Rates are in percent.

### Daily frame (`fetch_all()["daily"]`, weekdays 2018-01-01 → 2026-12-16)
| column | FRED id | units | notes |
|---|---|---|---|
| iorb | IORB (from 2021-07-29) + IOER (to 2021-07-28) | % | spliced, no overlap; the IORB series already includes the 2026-12-16 value (4.15) |
| rrp_rate | RRPONTSYAWARD | % | blank on days with no ON RRP award. That is about 70 days in 2020 and about 12 market holidays a year. Not filled. |
| target_upper / target_lower | DFEDTARU / DFEDTARL | % | |
| rrp_volume_bn | RRPONTSYD | $bn | daily ON RRP take-up |
| effr_fred | DFF | % | cross-check only. FRED's DFF is a 7-day series, so holidays carry the previous value. |
| sofr_fred | SOFR | % | cross-check only. On FRED it starts 2018-04-03. |

Weekend rows are dropped. Holiday rows stay in, with NaN for the market series.

### Weekly frame (`fetch_all()["weekly"]`, Wednesdays 2018-01-03 → 2026-12-09)
| column | FRED id | H.4.1 basis |
|---|---|---|
| reserves_wed_bn | WRBWFRBL | Wednesday level |
| reserves_wkavg_bn | WRESBAL | week average |
| tga_wed_bn | WDTGAL | Wednesday level |
| tga_wkavg_bn | WTREGEN | week average |
| rrp_wed_bn | WLRRAL | total reverse repos, Wednesday level |
| rrp_others_wed_bn | WLRRAOL | "others" (mostly ON RRP counterparties), Wednesday level |
| rrp_foreign_wed_bn | WLRRAFOIAL | foreign official and international accounts, Wednesday level |
| rrp_wkavg_bn / rrp_foreign_wkavg_bn | WLRRAA / WREPOFOR | week average |
| currency_wed_bn / currency_wkavg_bn | WCICL / WCURCIR | currency in circulation (includes Treasury coin) |
| fed_notes_wed_bn | WLFN | F.R. notes, net (the Fed's own currency liability) |
| other_deposits_wed_bn | WLODL | "Deposits: Other" (GSEs, DFMUs, international organisations) |
| nonreserve_deposits_wed_bn | WOFDRBORBL | all deposits other than reserve balances (TGA + foreign official + other) |
| term_deposits_wed_bn | TERMT | term deposit facility |
| other_liab_wed_bn | WLAD | other liabilities and accrued dividends (includes the remittances line) |
| earnings_remit_wed_bn | RESPPLLOPNWW | earnings remittances due; negative = deferred asset |
| total_liab_wed_bn | WLTLECL | total liabilities |
| capital_wed_bn | WCTCL | total capital |
| total_assets_wed_bn | WALCL | total assets |
| securities_wed_bn | WSHOSHO | securities held outright |
| treasuries_wed_bn | WSHOTSL | Treasuries held outright |
| bills_wed_bn | WSHOBL | bills held outright |
| mbs_wed_bn | WSHOMCB | agency MBS held outright |
| repo_assets_wed_bn | WORAL | repo on the asset side (SRF and FIMA repo) |
| loans_wed_bn | WLCFLL | loans |
| bank_assets_bn | TLAACBW027SBOG | H.8 total assets of all commercial banks, SA, $bn. Week ending Wednesday, so it lines up with the H.4.1 dates. |

Check: total_assets = total_liab + capital to within $1mn in every week. The narrower identity, assets = fed_notes + nonreserve deposits + RRP + other_liab + capital + reserves, leaves a residual of $0–115bn. That residual is the H.4.1 lines not pulled here: deferred availability cash items, and in 2020–21 the Treasury contributions to credit facilities (about $115bn). Use total_liab_wed_bn if an exact identity is needed.

### Quarterly frame (`fetch_all()["quarterly"]`)
| column | FRED id | notes |
|---|---|---|
| gdp_bn | GDP | nominal GDP, $bn SAAR. Dated at quarter start, 2018Q1–2026Q3. |

## Release timing (`release_date` columns, approximate)
- **H.4.1**: released Thursday 4:30pm ET for the week ending Wednesday. `release_date` = Wednesday + 1 day. If the Thursday is a federal holiday the release moves to Friday; the code ignores that.
- **H.8 bank assets**: released Friday of the following week. `bank_assets_release_date` = Wednesday + 9 days. Checked: the 2026-12-02 value was updated on FRED on 2026-12-11.
- **GDP**: `release_date` = quarter end + 30 days, standing in for BEA's advance estimate (actual dates are about 28–30 days after quarter end). The values are the **latest vintage**, so revisions published later are already in the history. This is a look-ahead caveat for any model that uses them, and it applies to H.8 bank assets as well.
- **Daily rates**: published the same day or the next business day.

## IDs changed from the brief
- Wednesday reserves: the brief suggested **WLRRAL**, which is reverse repos. The correct id is **WRBWFRBL**.
- TGA: the brief had the two ids swapped. **WDTGAL** is the Wednesday level and **WTREGEN** is the week average.
- Currency: **WCURCIR** is the week average. **WCICL** is the Wednesday level, and both are kept.
- Foreign RRP: **WREPOFOR** is the week average. The Wednesday level is **WLRRAFOIAL**.
- `WLODLL` ("Other deposits held by depository institutions") equals reserve balances, not GSE deposits. It is **not used**; WLODL is used instead.
- Added WLFN, WOFDRBORBL, WLTLECL, WCTCL, WLAD, RESPPLLOPNWW, TERMT, WLCFLL, WLRRAOL and WLRRAA so the balance sheet can be closed.
- No id failed. Every id above was checked on the FRED `series` endpoint.

## Sanity checks (2026-12-15 pull)
- IORB on 2026-12-16 = 4.15. OK
- WRESBAL on 2026-12-09 = 2,992,295 $mn, so reserves_wkavg_bn = 2,992.3. OK

## NY Fed Reserve Demand Elasticity (RDE)
- The page is at https://www.newyorkfed.org/research/reserve-demand-elasticity. The `/research/policy/rdec` URL in the brief returns 404.
- The data can be downloaded. The CSV behind the interactive chart is `https://www.newyorkfed.org/medialibrary/research/interactives/data/elasticity/elasticity-data.csv`, and the downloads tab also offers an xlsx. `fetch_nyfed_rde()` saves the CSV to `data/raw/nyfed_rde.csv` with these columns: `rde_p50, rde_p2_5, rde_p16, rde_p84, rde_p97_5, release_date_approx`. The sample runs 2010-01-20 → 2026-11-16, 725 rows, one estimate every 5 business days.
- Units, as stated on the page: the basis-point change in the spread between the federal funds rate and IORB for an increase in aggregate reserves equal to 1% of commercial banks' total assets.
- Latest release: 10:00 a.m. ET on November 19, 2026. The latest estimate is dated 2026-11-16: median −0.327, 68% band [−0.536, −0.110], 95% band [−0.704, +0.106].
- The page's November 2026 update says: "The elasticity of the federal funds rate to reserve changes is very small and statistically indistinguishable from zero. The estimate suggests that reserves remain abundant." (The 95% band includes zero. The 68% band does not.)
- Methodology, as described on the page: the method comes from Afonso, Giannone, La Spada and Williams (NY Fed Staff Report 1019, 2022, revised 2024). It uses expansions and contractions of the Fed's balance sheet to move along the reserve demand curve, and estimates the curve's slope each day at that day's reserve level, using only data available that day, so the estimates are real-time. The inputs are confidential daily aggregate reserves, normalised by commercial bank assets (FRED TLAACBW027SBOG, interpolated linearly to daily), and the daily volume-weighted fed funds rate minus IORB (IOER before July 2021). The estimate is re-run every five business days.
- Release schedule: at or shortly after 10 a.m. on the third Thursday of each month, or on the first business day after an FOMC blackout period if that Thursday falls inside one. `release_date_approx` is the next third Thursday after the estimate date and ignores the blackout shift.
