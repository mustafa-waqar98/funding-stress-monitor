"""Treasury cash data: TGA balance, DTS cash flows, auctions, public debt transactions.

Sources
-------
* Treasury Fiscal Data API (no key needed):
  https://api.fiscaldata.treasury.gov/services/api/fiscal_service
    - /v1/accounting/dts/operating_cash_balance           (DTS Table I)
    - /v1/accounting/dts/deposits_withdrawals_operating_cash (DTS Table II)
    - /v1/accounting/dts/federal_tax_deposits              (DTS Table IV, old format, to 2023-02-13)
    - /v1/accounting/dts/public_debt_transactions          (DTS Table IIIA)
    - /v1/accounting/od/auctions_query                     (auction announcements and results)
* TreasuryDirect auction API (no key), used only to top up auctions_query, which
  lags by several weeks: https://www.treasurydirect.gov/TA_WS/securities/search

Usage (from the repo root):
    from src.data.treasury import fetch_all
    data = fetch_all()              # uses cached CSVs in data/raw where they exist
    data = fetch_all(refresh=True)  # re-downloads everything

Units: the DTS reports millions of dollars and the auction data report dollars.
Everything is converted to billions of dollars and the column names end in `_bn`.

See data/SOURCES_treasury.md for the format changes in the DTS and how they are
handled.
"""
import time

import numpy as np
import pandas as pd
import requests

from src.config import DATA_RAW, START_DATE, USER_AGENT

FISCAL_API = "https://api.fiscaldata.treasury.gov/services/api/fiscal_service"
TREASURYDIRECT_SEARCH = "https://www.treasurydirect.gov/TA_WS/securities/search"

# Auctions are pulled from 2015 regardless of START_DATE so that we can see which
# outstanding coupons mature inside the sample.
AUCTIONS_START = "1990-01-01"  # far enough back to cover every coupon still maturing (30-year bonds)

CACHE_FILES = {
    "tga": DATA_RAW / "treasury_tga_daily.csv",
    "flows": DATA_RAW / "treasury_dts_flows.csv",
    "auctions": DATA_RAW / "treasury_auctions.csv",
    "pdt": DATA_RAW / "treasury_public_debt_transactions.csv",
    "mspd": DATA_RAW / "treasury_mspd_marketable.csv",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _get(url, params, tries=3):
    """GET with a couple of retries. Returns the decoded JSON."""
    for attempt in range(tries):
        try:
            r = requests.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=120)
            r.raise_for_status()
            return r.json()
        except (requests.RequestException, ValueError):
            if attempt == tries - 1:
                raise
            time.sleep(2 * (attempt + 1))


def _fiscal_get_all(endpoint, filters=None, fields=None, sort=None):
    """Download every page of a Fiscal Data endpoint into one DataFrame.

    `filters` is the API's filter string, e.g. "record_date:gte:2018-01-01".
    requests URL-encodes the square brackets in page[size] / page[number] for us.
    """
    params = {"page[size]": 10000, "page[number]": 1}
    if filters:
        params["filter"] = filters
    if fields:
        params["fields"] = ",".join(fields)
    if sort:
        params["sort"] = sort

    rows = []
    while True:
        payload = _get(FISCAL_API + endpoint, params)
        rows.extend(payload["data"])
        total_pages = payload["meta"]["total-pages"]
        if params["page[number]"] >= total_pages:
            break
        params["page[number]"] += 1
    return pd.DataFrame(rows)


def _num(s):
    """Fiscal Data sends numbers as strings and missing values as the string 'null'."""
    return pd.to_numeric(s.replace({"null": np.nan, "": np.nan}), errors="coerce")


def _read_cache(path, start=None, index_col="date"):
    """Return the cached frame, or None if there is no usable cache.

    If the cache starts well after the requested start date we treat it as unusable
    so the caller re-downloads with the earlier start.
    """
    if not path.exists():
        return None
    df = pd.read_csv(path, parse_dates=[index_col] if index_col else None, low_memory=False)
    if index_col:
        df = df.set_index(index_col)
    if start is not None and len(df):
        first = df.index.min() if index_col else None
        if first is not None and first > pd.Timestamp(start) + pd.Timedelta(days=7):
            return None
        df = df[df.index >= pd.Timestamp(start)]
    return df


# ---------------------------------------------------------------------------
# 1. TGA daily balance (DTS Table I)
# ---------------------------------------------------------------------------

def fetch_tga_daily(start=START_DATE, refresh=False):
    """Daily Treasury General Account closing balance, $bn, indexed by `date`.

    Columns
        tga_close_bn  closing balance of the account at the Fed (the number that
                      matters for reserves). Matches H.4.1 WDTGAL exactly on Wednesdays.
        tga_open_bn   opening balance (equals the previous day's close throughout).
        ttl_bn        Treasury Tax and Loan note accounts at commercial banks. The
                      program was wound down in 2011-12 and DTS stopped showing the
                      line after 2012, so this is NaN for anything after that.
        dts_format    which Table I layout the row came from (see below).

    Table I layouts (account_type values):
        'fra'        to 2021-09-30: "Federal Reserve Account", close in close_today_bal
        'tga'        2021-10-01 to 2022-04-15: renamed "Treasury General Account (TGA)",
                     close still in close_today_bal
        'tga_rows'   from 2022-04-18: separate "...Opening Balance" / "...Closing Balance"
                     rows. close_today_bal is the string 'null' and the closing balance
                     sits in the open_today_bal column of the "Closing Balance" row.
    """
    path = CACHE_FILES["tga"]
    if not refresh:
        cached = _read_cache(path, start)
        if cached is not None:
            return cached

    raw = _fiscal_get_all("/v1/accounting/dts/operating_cash_balance",
                          filters=f"record_date:gte:{start}")
    raw["date"] = pd.to_datetime(raw["record_date"])
    raw["close"] = _num(raw["close_today_bal"])
    raw["open"] = _num(raw["open_today_bal"])
    acct = raw["account_type"]

    # Old layouts: one row per account per day with both open and close.
    old = raw[acct.isin(["Federal Reserve Account", "Treasury General Account (TGA)"])]
    old = old.set_index("date")[["open", "close", "account_type"]]
    old["dts_format"] = np.where(old["account_type"] == "Federal Reserve Account", "fra", "tga")

    # New layout: opening and closing balances are separate rows, both reported
    # in the open_today_bal column.
    new_open = raw[acct == "Treasury General Account (TGA) Opening Balance"].set_index("date")["open"]
    new_close = raw[acct == "Treasury General Account (TGA) Closing Balance"].set_index("date")["open"]
    new = pd.DataFrame({"open": new_open, "close": new_close})
    new["dts_format"] = "tga_rows"

    out = pd.concat([old[["open", "close", "dts_format"]], new]).sort_index()
    if out.index.duplicated().any():
        raise ValueError("TGA: more than one layout on the same date, check the parsing")

    # TT&L accounts (only exist in pre-2013 data).
    ttl = raw[acct.str.contains("Tax and Loan", na=False)].groupby("date")["close"].sum()

    tga = pd.DataFrame(index=out.index)
    tga.index.name = "date"
    tga["tga_close_bn"] = out["close"] / 1000
    tga["tga_open_bn"] = out["open"] / 1000
    tga["ttl_bn"] = (ttl / 1000).reindex(tga.index)
    tga["dts_format"] = out["dts_format"]

    tga.to_csv(path)
    return tga


# ---------------------------------------------------------------------------
# 2. DTS deposits and withdrawals (Table II, plus Table IV for old tax detail)
# ---------------------------------------------------------------------------

# Row labels for the series we pull out of Table II. Regexes, so that the
# "(Table III-B)" -> "(Table IIIB)" rename on 2022-09-12 is covered.
DEBT_ISSUES_PAT = r"^Public Debt Cash Issues"
DEBT_REDEMP_PAT = r"^Public Debt Cash Redemp"

# Tax lines from 2023-02-14 (new Table II layout).
NEW_WITHHELD = ["Taxes - Withheld Individual/FICA"]
NEW_CORPORATE = ["Taxes - Corporate Income"]
NEW_INDIVIDUAL = ["Taxes - Non Withheld Ind/SECA Electronic", "Taxes - Non Withheld Ind/SECA Other"]

# Before 2023-02-14 the electronic tax deposits came as one line in Table II
# ("Cash FTD's Received (Table IV)") and the split by tax type was in Table IV.
OLD_IND_TABLE2 = ["Individual Income and Employment Taxes, Not Withheld"]
OLD_WITHHELD_T4 = ["Withheld Income and Employment Taxes"]
OLD_CORPORATE_T4 = ["Corporation Income Taxes"]
OLD_INDIVIDUAL_T4 = ["Individual Income Taxes"]

# The first day of the new tax layout.
NEW_TAX_LAYOUT_DATE = pd.Timestamp("2023-02-14")


def fetch_dts_flows(start=START_DATE, refresh=False):
    """Daily TGA deposits, withdrawals and key components, $bn ("Today" amounts).

    Columns
        total_deposits_bn, total_withdrawals_bn
        debt_cash_issues_bn, debt_cash_redemptions_bn   (Table IIIB cash basis)
        withheld_taxes_bn, corporate_taxes_bn, individual_nonwithheld_taxes_bn
        primary_flow_bn = (deposits - debt issues) - (withdrawals - debt redemptions)

    Totals: from 2022-04-18 the API carries explicit total rows. Before that there
    are no total rows, so we add up every TGA line item (excluding the
    Short-Term Cash Investments account). The sum matches the explicit totals to
    within +/- $10mn of rounding where both exist.

    Taxes: see the constants above. Before 2023-02-14 withheld and corporate taxes
    come from Table IV, which reports deposits gross of a small "inter-agency
    transfers" line; individual non-withheld is Table IV "Individual Income Taxes"
    plus the Table II "Individual Income and Employment Taxes, Not Withheld" line.
    """
    path = CACHE_FILES["flows"]
    if not refresh:
        cached = _read_cache(path, start)
        if cached is not None:
            return cached

    t2 = _fiscal_get_all("/v1/accounting/dts/deposits_withdrawals_operating_cash",
                         filters=f"record_date:gte:{start}")
    t2["date"] = pd.to_datetime(t2["record_date"])
    t2["amt"] = _num(t2["transaction_today_amt"]) / 1000
    catg = t2["transaction_catg"].replace("null", np.nan)
    acct = t2["account_type"]

    is_total_row = acct.str.startswith("Treasury General Account Total")
    is_subtotal = catg.str.startswith("Sub-Total", na=False)
    # Line items: everything in the main cash account. "Other Withdrawals" shows up
    # as an account_type on 2020-08-14 only (a labelling slip in the source); those
    # rows are needed to make that day add up, so they are kept.
    is_item = ~is_total_row & ~is_subtotal & (acct != "Short-Term Cash Investments")

    def daily(mask, kind=None):
        m = mask if kind is None else mask & (t2["transaction_type"] == kind)
        return t2[m].groupby("date")["amt"].sum()

    # Totals: explicit rows where they exist, otherwise the sum of the items.
    dep_items = daily(is_item, "Deposits")
    wd_items = daily(is_item, "Withdrawals")
    dep_total = daily(acct == "Treasury General Account Total Deposits")
    wd_total = daily(acct == "Treasury General Account Total Withdrawals")

    flows = pd.DataFrame(index=dep_items.index.union(dep_total.index))
    flows.index.name = "date"
    flows["total_deposits_bn"] = dep_total.reindex(flows.index).fillna(dep_items)
    flows["total_withdrawals_bn"] = wd_total.reindex(flows.index).fillna(wd_items)

    flows["debt_cash_issues_bn"] = daily(is_item & catg.str.contains(DEBT_ISSUES_PAT, na=False))
    flows["debt_cash_redemptions_bn"] = daily(is_item & catg.str.contains(DEBT_REDEMP_PAT, na=False))

    # Taxes, new layout (Table II only).
    new_wh = daily(is_item & catg.isin(NEW_WITHHELD))
    new_corp = daily(is_item & catg.isin(NEW_CORPORATE))
    new_ind = daily(is_item & catg.isin(NEW_INDIVIDUAL))

    # Taxes, old layout (Table II line + Table IV split). Table IV stops on 2023-02-13,
    # so only ask for it when the sample starts before then.
    old_wh = old_corp = old_ind = pd.Series(dtype=float)
    if pd.Timestamp(start) < NEW_TAX_LAYOUT_DATE:
        t4 = _fiscal_get_all("/v1/accounting/dts/federal_tax_deposits",
                             filters=f"record_date:gte:{start}")
        t4["date"] = pd.to_datetime(t4["record_date"])
        t4["amt"] = _num(t4["tax_deposit_today_amt"]) / 1000
        t4_type = t4["tax_deposit_type"]
        old_wh = t4[t4_type.isin(OLD_WITHHELD_T4)].groupby("date")["amt"].sum()
        old_corp = t4[t4_type.isin(OLD_CORPORATE_T4)].groupby("date")["amt"].sum()
        old_ind_t4 = t4[t4_type.isin(OLD_INDIVIDUAL_T4)].groupby("date")["amt"].sum()
        old_ind_t2 = daily(is_item & catg.isin(OLD_IND_TABLE2))
        old_ind = old_ind_t4.add(old_ind_t2, fill_value=0)

    def splice(old_s, new_s):
        old_s = old_s[old_s.index < NEW_TAX_LAYOUT_DATE]
        new_s = new_s[new_s.index >= NEW_TAX_LAYOUT_DATE]
        return pd.concat([old_s, new_s]).reindex(flows.index)

    flows["withheld_taxes_bn"] = splice(old_wh, new_wh)
    flows["corporate_taxes_bn"] = splice(old_corp, new_corp)
    flows["individual_nonwithheld_taxes_bn"] = splice(old_ind, new_ind)

    flows["primary_flow_bn"] = (
        (flows["total_deposits_bn"] - flows["debt_cash_issues_bn"])
        - (flows["total_withdrawals_bn"] - flows["debt_cash_redemptions_bn"])
    )

    flows = flows.round(3)
    flows.to_csv(path)
    return flows


def tga_identity_residual(tga, flows):
    """TGA(t) - TGA(t-1) - (deposits - withdrawals), in $bn.

    Should be zero up to rounding (the DTS reports whole $mn), so anything bigger
    than a few hundredths of a $bn points to a parsing problem.
    """
    change = tga["tga_close_bn"].diff()
    net = flows["total_deposits_bn"] - flows["total_withdrawals_bn"]
    return (change - net).dropna().rename("tga_identity_resid_bn")


# ---------------------------------------------------------------------------
# 3. Auctions (Fiscal Data auctions_query, topped up from TreasuryDirect)
# ---------------------------------------------------------------------------

AUCTION_COLUMNS = [
    "cusip", "security_type", "security_term", "announcemt_date", "auction_date",
    "issue_date", "maturity_date", "offering_amt_bn", "total_accepted_bn",
    "soma_accepted_bn", "soma_holdings_bn", "reopening", "cash_management_bill",
    "tips", "frn", "int_rate", "high_yield", "high_discnt_rate", "high_investment_rate",
    "high_discnt_margin", "bid_to_cover_ratio", "status", "source",
]


def _yes(s):
    return s.astype(str).str.strip().str.lower().eq("yes")


def _auctions_fiscaldata(start):
    raw = _fiscal_get_all("/v1/accounting/od/auctions_query",
                          filters=f"auction_date:gte:{start}")
    out = pd.DataFrame({
        "cusip": raw["cusip"],
        "security_type": raw["security_type"],
        "security_term": raw["security_term"],
        "announcemt_date": raw["announcemt_date"],
        "auction_date": raw["auction_date"],
        "issue_date": raw["issue_date"],
        "maturity_date": raw["maturity_date"],
        "offering_amt_bn": _num(raw["offering_amt"]) / 1e9,
        "total_accepted_bn": _num(raw["total_accepted"]) / 1e9,
        "soma_accepted_bn": _num(raw["soma_accepted"]) / 1e9,
        "soma_holdings_bn": _num(raw["soma_holdings"]) / 1e9,
        "reopening": _yes(raw["reopening"]),
        "cash_management_bill": _yes(raw["cash_management_bill_cmb"]),
        "tips": _yes(raw["inflation_index_security"]),
        "frn": _yes(raw["floating_rate"]),
        "int_rate": _num(raw["int_rate"]),
        "high_yield": _num(raw["high_yield"]),
        "high_discnt_rate": _num(raw["high_discnt_rate"]),
        "high_investment_rate": _num(raw["high_investment_rate"]),
        "high_discnt_margin": _num(raw["high_discnt_margin"]),
        "bid_to_cover_ratio": _num(raw["bid_to_cover_ratio"]),
    })
    out["source"] = "fiscaldata"
    return out


def _auctions_treasurydirect(start, end):
    """Auctions announced between start and end from the TreasuryDirect API.

    Field names differ from Fiscal Data. Mapping checked on 179 auctions that are
    in both sources (May-Oct 2026): amounts, rates and dates agree exactly.
    The auction date is `competitiveAuctionCloseDate`; total accepted is
    `grandTotalParAwarded` (includes SOMA add-ons, as in Fiscal Data);
    SOMA accepted is `somaNoncompetitiveParAwarded`.
    """
    rows = []
    # Query month by month to stay well under the API's page cap.
    for month_start in pd.date_range(pd.Timestamp(start).replace(day=1), end, freq="MS"):
        month_end = month_start + pd.offsets.MonthEnd(0)
        params = {"startDate": month_start.strftime("%Y-%m-%d"),
                  "endDate": month_end.strftime("%Y-%m-%d"),
                  "dateFieldName": "announcementDate", "format": "json"}
        rows.extend(_get(TREASURYDIRECT_SEARCH, params))
    if not rows:
        return pd.DataFrame(columns=AUCTION_COLUMNS)
    raw = pd.DataFrame(rows)
    raw = raw.where(raw.ne(""), np.nan)  # TreasuryDirect uses "" for missing

    def date(col):
        return raw[col].str[:10]

    sec_kind = raw["type"].fillna("")
    out = pd.DataFrame({
        "cusip": raw["cusip"],
        "security_type": raw["securityType"],
        "security_term": raw["securityTerm"],
        "announcemt_date": date("announcementDate"),
        "auction_date": date("competitiveAuctionCloseDate"),
        "issue_date": date("issueDate"),
        "maturity_date": date("maturityDate"),
        "offering_amt_bn": pd.to_numeric(raw["offeringAmount"], errors="coerce") / 1e9,
        "total_accepted_bn": pd.to_numeric(raw["grandTotalParAwarded"], errors="coerce") / 1e9,
        "soma_accepted_bn": pd.to_numeric(raw["somaNoncompetitiveParAwarded"], errors="coerce") / 1e9,
        "soma_holdings_bn": pd.to_numeric(raw["somaHoldings"], errors="coerce") / 1e9,
        "reopening": _yes(raw["reopening"]),
        "cash_management_bill": _yes(raw["cashManagementBill"]) | sec_kind.eq("CMB"),
        "tips": sec_kind.eq("TIPS"),
        "frn": sec_kind.eq("FRN"),
        "int_rate": pd.to_numeric(raw["interestRate"], errors="coerce"),
        "high_yield": pd.to_numeric(raw["highYield"], errors="coerce"),
        "high_discnt_rate": pd.to_numeric(raw["highRate"], errors="coerce"),
        "high_investment_rate": pd.to_numeric(raw["investmentRate"], errors="coerce"),
        "high_discnt_margin": pd.to_numeric(raw["highDiscountMargin"], errors="coerce"),
        "bid_to_cover_ratio": pd.to_numeric(raw["bidToCoverRatio"], errors="coerce"),
    })
    out["source"] = "treasurydirect"
    return out


def fetch_auctions(refresh=False):
    """All Treasury auctions from 2015, including announced-but-not-yet-held ones.

    Amounts are in $bn (par). `status` is 'auctioned' once results are in
    (total_accepted_bn filled) and 'announced' before that. Rows with a missing
    offering amount would be tentative schedule entries; none survive the merge.

    The Fiscal Data auctions_query dataset is the primary source but it lags (on
    2026-12-15 its newest record was the 2026-10-22 auction, with no results).
    We therefore top it up from TreasuryDirect for auctions announced from 30 days
    before the last Fiscal Data announcement onward. Where both sources have the
    same (cusip, auction_date), the Fiscal Data row is kept if it has results,
    otherwise the TreasuryDirect row. `source` says which one each row came from.
    """
    path = CACHE_FILES["auctions"]
    if not refresh and path.exists():
        return pd.read_csv(path, parse_dates=["announcemt_date", "auction_date", "issue_date",
                                              "maturity_date"])

    fd = _auctions_fiscaldata(AUCTIONS_START)

    td_start = pd.Timestamp(fd["announcemt_date"].max()) - pd.Timedelta(days=30)
    td_end = pd.Timestamp.today().normalize() + pd.offsets.MonthEnd(1)
    try:
        td = _auctions_treasurydirect(td_start, td_end)
    except (requests.RequestException, ValueError) as exc:
        print(f"TreasuryDirect top-up failed ({exc}); using Fiscal Data only")
        td = pd.DataFrame(columns=AUCTION_COLUMNS)

    key = ["cusip", "auction_date"]
    fd_has_results = fd["total_accepted_bn"].notna()
    td_keys = set(map(tuple, td[key].values))
    # Drop Fiscal Data rows without results when TreasuryDirect has the same auction.
    drop_fd = ~fd_has_results & fd[key].apply(tuple, axis=1).isin(td_keys)
    fd = fd[~drop_fd]
    fd_keys = set(map(tuple, fd[key].values))
    td = td[~td[key].apply(tuple, axis=1).isin(fd_keys)] if len(td) else td

    auctions = pd.concat([fd, td], ignore_index=True)
    auctions["status"] = np.where(auctions["total_accepted_bn"].notna(), "auctioned", "announced")
    for col in ["announcemt_date", "auction_date", "issue_date", "maturity_date"]:
        auctions[col] = pd.to_datetime(auctions[col], errors="coerce")
    auctions = auctions[AUCTION_COLUMNS].sort_values(["auction_date", "security_type", "security_term"])
    auctions = auctions.reset_index(drop=True)

    auctions.to_csv(path, index=False)
    return auctions


def fetch_upcoming_auctions_fiscaldata():
    """The Fiscal Data upcoming_auctions dataset, for reference only (not cached).

    It holds tentative schedule rows (often with no offering amount) and on
    2026-12-15 had nothing newer than record_date 2026-10-16, so fetch_auctions
    does not use it.
    """
    raw = _fiscal_get_all("/v1/accounting/od/upcoming_auctions", sort="-record_date")
    raw["offering_amt_bn"] = _num(raw["offering_amt"]) / 1e9
    return raw.drop(columns=["offering_amt"])


# ---------------------------------------------------------------------------
# 4. Public debt transactions (DTS Table IIIA)
# ---------------------------------------------------------------------------

def fetch_public_debt_transactions(start=START_DATE, refresh=False):
    """Daily public debt issues and redemptions by security type, $bn, tidy format.

    Columns: date, transaction_type ('Issues'/'Redemptions'), security_market
    ('Marketable'/'Nonmarketable'), security_type (e.g. 'Bills', 'Notes', 'Bonds',
    'Government Account Series'), security_type_desc (e.g. 'Regular Series' or
    'Cash Management Series' for bills), amount_bn.

    Caveats: Table IIIA is at face value, not cash. Bills and coupons issued at a
    discount bring in less cash than shown (Table IIIB adjusts for this). TIPS and
    FRNs are inside 'Notes'/'Bonds'. 'Government Account Series' and the TIPS
    'Inflation-Protected Securities Increment' are non-cash. Use
    bill_coupon_net_issuance() for the marketable bill vs coupon summary.
    """
    path = CACHE_FILES["pdt"]
    if not refresh and path.exists():
        cached = pd.read_csv(path, parse_dates=["date"])
        if cached["date"].min() <= pd.Timestamp(start) + pd.Timedelta(days=7):
            return cached[cached["date"] >= pd.Timestamp(start)].reset_index(drop=True)

    raw = _fiscal_get_all("/v1/accounting/dts/public_debt_transactions",
                          filters=f"record_date:gte:{start}")
    pdt = pd.DataFrame({
        "date": pd.to_datetime(raw["record_date"]),
        "transaction_type": raw["transaction_type"],
        "security_market": raw["security_market"],
        "security_type": raw["security_type"],
        "security_type_desc": raw["security_type_desc"].replace("null", np.nan),
        "amount_bn": _num(raw["transaction_today_amt"]) / 1000,
    })
    pdt = pdt.sort_values(["date", "transaction_type", "security_market", "security_type"])
    pdt = pdt.reset_index(drop=True)

    pdt.to_csv(path, index=False)
    return pdt


def bill_coupon_net_issuance(pdt):
    """Daily marketable bills vs coupons (notes + bonds), face value, $bn.

    Returns columns bills_issued_bn, bills_redeemed_bn, bills_net_bn,
    coupons_issued_bn, coupons_redeemed_bn, coupons_net_bn.
    """
    mkt = pdt[pdt["security_market"] == "Marketable"].copy()
    mkt["bucket"] = mkt["security_type"].map({"Bills": "bills", "Notes": "coupons", "Bonds": "coupons"})
    mkt = mkt.dropna(subset=["bucket"])
    wide = mkt.pivot_table(index="date", columns=["bucket", "transaction_type"],
                           values="amount_bn", aggfunc="sum").fillna(0)
    out = pd.DataFrame(index=wide.index)
    for b in ["bills", "coupons"]:
        out[f"{b}_issued_bn"] = wide[(b, "Issues")]
        out[f"{b}_redeemed_bn"] = wide[(b, "Redemptions")]
        out[f"{b}_net_bn"] = out[f"{b}_issued_bn"] - out[f"{b}_redeemed_bn"]
    return out


# ---------------------------------------------------------------------------
# 5. Everything
# ---------------------------------------------------------------------------

def fetch_mspd(start="2022-11-30", refresh=False):
    """Marketable debt outstanding by CUSIP at each month-end (MSPD Table III).

    Endpoint /v1/debt/mspd/mspd_table_3_market. Amounts in $bn. A security with
    reopenings has one row per issue; only one of them carries the outstanding
    amount, so we sum by CUSIP. Outstanding is net of buybacks, which the
    auction data cannot see. The MSPD for a month is published on about the
    4th business day of the next month; `release_date` = record date + 7 days
    is a conservative approximation.
    """
    path = CACHE_FILES["mspd"]
    if not refresh and path.exists():
        return pd.read_csv(path, parse_dates=["record_date", "maturity_date", "release_date"])
    raw = _fiscal_get_all("/v1/debt/mspd/mspd_table_3_market",
                          filters=f"record_date:gte:{start}",
                          fields=["record_date", "security_class1_desc", "security_class2_desc",
                                  "maturity_date", "outstanding_amt"])
    df = pd.DataFrame({
        "record_date": pd.to_datetime(raw["record_date"]),
        "security_class": raw["security_class1_desc"],
        "cusip": raw["security_class2_desc"],
        "maturity_date": pd.to_datetime(raw["maturity_date"], errors="coerce"),
        "outstanding_bn": _num(raw["outstanding_amt"]).fillna(0.0) / 1e3,
    })
    # Keep real CUSIP rows (subtotal lines have descriptive text instead).
    df = df[df["cusip"].astype(str).str.len() == 9]
    df = (df.groupby(["record_date", "cusip"])
            .agg(security_class=("security_class", "first"), maturity_date=("maturity_date", "first"),
                 outstanding_bn=("outstanding_bn", "sum"))
            .reset_index())
    df["release_date"] = df["record_date"] + pd.Timedelta(days=7)
    df.to_csv(path, index=False)
    return df


def fetch_all(refresh=False):
    """Fetch every Treasury dataset. Returns a dict of DataFrames."""
    return {
        "tga": fetch_tga_daily(refresh=refresh),
        "dts_flows": fetch_dts_flows(refresh=refresh),
        "auctions": fetch_auctions(refresh=refresh),
        "public_debt_transactions": fetch_public_debt_transactions(refresh=refresh),
        "mspd": fetch_mspd(refresh=refresh),
    }


if __name__ == "__main__":
    data = fetch_all(refresh=True)
    for name, df in data.items():
        print(name, df.shape)
