"""Downloads from the New York Fed Markets Data API (https://markets.newyorkfed.org/api).

Endpoints used (all JSON, no key needed):

  Reference rates
    /api/rates/secured/{sofr|tgcr|bgcr}/search.json?startDate=..&endDate=..
    /api/rates/unsecured/effr/search.json?startDate=..&endDate=..
    fallback: /api/rates/all/search.json (same fields, all rates mixed, filtered by "type")
  Repo and reverse repo operations
    /api/rp/results/search.json?startDate=..&endDate=..  (all repo and RRP operations,
      with per-collateral "details" and, for RRP, "propositions" by counterparty type)
    fallback for RRP: /api/rp/reverserepo/propositions/search.json (amounts and
      counterparty-type split only, no rate or counterparty count)
    fallback for repo: /api/rp/results/search.json with operationTypes=repo
  SOMA
    /api/soma/asofdates/list.json  (all weekly as-of dates, newest first)
    /api/soma/tsy/get/asof/{date}.json  (Treasury holdings by CUSIP)
    fallbacks: /api/soma/asofdates/latest.json and /api/soma/tsy/get/all/asof/{date}.json

Units
  Rates are in percent. All amounts in the output tables are in $ billions
  (column names end in _bn), except SOMA par_value which is in dollars
  (a par_value_bn column is added alongside). The API reports reference-rate volumes
  in $bn (rounded to whole billions) and operation amounts in dollars.

Quirks and timing
  - SOFR, TGCR and BGCR start on 2018-04-02. For business day t they are published
    around 8:00 ET on t+1 and may be revised once, around 2:30 pm ET the same morning,
    if an error larger than 1bp is found. The revisionIndicator field has been blank
    for every observation we have downloaded, so sofr_revised is always False so far.
  - EFFR (and its target range) for day t is published around 9:00 ET on t+1.
  - ON RRP results are published around 1:15 pm ET on the operation day. Morning
    standing repo operations close at 8:30 ET and afternoon ones at 1:45 pm ET.
  - Missing numbers come back as empty strings or "NA" (e.g. SOFR percentiles on
    2019-05-31 and 2021-08-05, flagged with footnoteId 2). These become NaN.
  - The ON RRP award rate is omitted by the API on days when nothing was accepted
    (73 days in 2019-2021), so rrp_award_rate is NaN there.
  - The RRP counterparty-type split ("propositions") is missing from both the results
    and the propositions endpoints from 2026-11-02 onward (as of 2026-12-15), so
    rrp_mmf_bn etc. are NaN for those days. It may be published later; refresh then.
  - Repo results before Sep 2021 carry no minimum bid rate, so repo_min_bid_rate
    is NaN for 2018-05-09..2021-09-17.
  - Some days have more than one RRP operation: small value exercises (SVEs) at
    10:00-11:00 ET, and a few term RRP tests in 2018-2019. Amounts are summed.
  - SOMA as-of dates are usually Wednesdays but move to Tuesday in holiday weeks.
    Asking for a date that is not an as-of date returns an empty list.
  - The API returns today's operation results as soon as they are released, so the
    operations tables can run one day past the reference rates.
"""
import time
from datetime import date

import pandas as pd
import requests

from src.config import DATA_RAW, START_DATE, USER_AGENT

BASE_URL = "https://markets.newyorkfed.org/api"

REF_RATE_PATHS = {
    "sofr": "rates/secured/sofr",
    "tgcr": "rates/secured/tgcr",
    "bgcr": "rates/secured/bgcr",
    "effr": "rates/unsecured/effr",
}

# Field names in the API -> suffix used in our column names.
REF_RATE_FIELDS = {
    "percentRate": "rate",
    "percentPercentile1": "p1",
    "percentPercentile25": "p25",
    "percentPercentile75": "p75",
    "percentPercentile99": "p99",
    "volumeInBillions": "volume_bn",
}

CACHE_REF_RATES = DATA_RAW / "nyfed_reference_rates.csv"
CACHE_RRP = DATA_RAW / "nyfed_rrp_operations.csv"
CACHE_REPO = DATA_RAW / "nyfed_repo_operations.csv"


# ---------------------------------------------------------------------------
# Small helpers
# ---------------------------------------------------------------------------

def _get_json(path, params=None, tries=3):
    """GET a JSON endpoint under BASE_URL, retrying a couple of times on errors."""
    url = f"{BASE_URL}/{path}"
    last_error = None
    for attempt in range(tries):
        try:
            resp = requests.get(url, params=params, headers={"User-Agent": USER_AGENT}, timeout=60)
            resp.raise_for_status()
            return resp.json()
        except (requests.RequestException, ValueError) as err:
            last_error = err
            time.sleep(2 * (attempt + 1))
    raise RuntimeError(f"NY Fed request failed: {url} {params} ({last_error})")


def _to_float(value):
    """Convert an API value to float; empty strings, 'NA' and None become NaN."""
    if value is None:
        return float("nan")
    if isinstance(value, str):
        value = value.strip().replace(",", "")
        if value == "" or value.upper() in ("NA", "N/A", "NAN"):
            return float("nan")
    try:
        return float(value)
    except (TypeError, ValueError):
        return float("nan")


def _year_chunks(start, end):
    """Split [start, end] into calendar-year pieces as (start, end) date strings."""
    start = pd.Timestamp(start)
    end = pd.Timestamp(end)
    chunks = []
    for year in range(start.year, end.year + 1):
        lo = max(start, pd.Timestamp(year, 1, 1))
        hi = min(end, pd.Timestamp(year, 12, 31))
        chunks.append((lo.strftime("%Y-%m-%d"), hi.strftime("%Y-%m-%d")))
    return chunks


def _read_cache(path):
    df = pd.read_csv(path, index_col="date", parse_dates=["date"])
    # Flag columns come back from CSV as text or object when they contain blanks.
    for col in df.columns:
        if col.endswith("_revised") or col.endswith("_has_term_op"):
            df[col] = df[col].map({True: True, False: False, "True": True, "False": False}).astype("boolean")
    return df


def _slice(df, start, end):
    """Restrict a date-indexed frame to [start, end]."""
    out = df.loc[df.index >= pd.Timestamp(start)]
    if end is not None:
        out = out.loc[out.index <= pd.Timestamp(end)]
    return out


def _today():
    return date.today().strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# 1. Reference rates
# ---------------------------------------------------------------------------

def _fetch_one_rate(name, start, end):
    """Download one reference rate as a list of API records, year by year."""
    records = []
    for lo, hi in _year_chunks(start, end):
        params = {"startDate": lo, "endDate": hi}
        try:
            data = _get_json(f"{REF_RATE_PATHS[name]}/search.json", params)
            records += data.get("refRates", [])
        except RuntimeError as err:
            # Fallback: the combined endpoint, filtered to this rate.
            print(f"  {name} {lo}..{hi}: primary endpoint failed ({err}); trying rates/all")
            data = _get_json("rates/all/search.json", params)
            records += [r for r in data.get("refRates", []) if r.get("type", "").lower() == name]
    return records


def fetch_reference_rates(start=START_DATE, end=None, refresh=False):
    """Daily SOFR, TGCR, BGCR and EFFR with percentiles and volumes.

    Returns a DataFrame indexed by effective date with columns such as
    sofr_rate, sofr_p1, sofr_p25, sofr_p75, sofr_p99, sofr_volume_bn (percent, $bn),
    sofr_revised, effr_target_from, effr_target_to.
    The cache holds the full history from START_DATE; start/end just slice it.
    """
    if CACHE_REF_RATES.exists() and not refresh:
        return _slice(_read_cache(CACHE_REF_RATES), start, end)

    fetch_end = _today()
    pieces = []
    for name in REF_RATE_PATHS:
        records = _fetch_one_rate(name, START_DATE, fetch_end)
        rows = []
        for r in records:
            row = {"date": r.get("effectiveDate")}
            for api_field, suffix in REF_RATE_FIELDS.items():
                row[f"{name}_{suffix}"] = _to_float(r.get(api_field))
            if name == "sofr":
                row["sofr_revised"] = str(r.get("revisionIndicator", "")).strip().upper() in ("Y", "YES", "R", "TRUE")
            if name == "effr":
                row["effr_target_from"] = _to_float(r.get("targetRateFrom"))
                row["effr_target_to"] = _to_float(r.get("targetRateTo"))
            rows.append(row)
        df = pd.DataFrame(rows)
        df["date"] = pd.to_datetime(df["date"])
        # Keep one row per day (the API should not duplicate, but be safe).
        df = df.drop_duplicates("date", keep="first").set_index("date").sort_index()
        pieces.append(df)
        print(f"  {name}: {len(df)} days")

    out = pd.concat(pieces, axis=1).sort_index()
    out.index.name = "date"
    # Nullable boolean: NA before SOFR starts (2018-04-02), True/False after.
    out["sofr_revised"] = out["sofr_revised"].astype("boolean")
    out.to_csv(CACHE_REF_RATES)
    return _slice(out, start, end)


# ---------------------------------------------------------------------------
# 2 and 3. Repo / reverse repo operations
# ---------------------------------------------------------------------------

def _fetch_operations(start, end, op_type):
    """Download raw repo/RRP operation records between start and end, year by year.

    op_type is "Reverse Repo" or "Repo"; records of the other type are dropped.
    Returns (records, used_fallback).
    """
    records = []
    used_fallback = False
    for lo, hi in _year_chunks(start, end):
        params = {"startDate": lo, "endDate": hi}
        try:
            data = _get_json("rp/results/search.json", params)
        except RuntimeError as err:
            print(f"  rp results {lo}..{hi} failed ({err}); trying fallback")
            used_fallback = True
            if op_type == "Reverse Repo":
                data = _get_json("rp/reverserepo/propositions/search.json", params)
            else:
                data = _get_json("rp/results/search.json", dict(params, operationTypes="repo"))
        ops = data.get("repo", {}).get("operations", [])
        records += [op for op in ops if op.get("operationType") == op_type]
    return records, used_fallback


def fetch_rrp_operations(start=START_DATE, end=None, refresh=False):
    """Daily overnight reverse repo (ON RRP) results.

    Columns: rrp_accepted_bn, rrp_submitted_bn, rrp_counterparties, rrp_award_rate,
    rrp_n_ops, rrp_term_accepted_bn, rrp_has_term_op, and the counterparty-type split
    rrp_mmf_bn, rrp_gse_bn, rrp_bank_bn, rrp_pd_bn. Amounts in $bn, rate in percent.
    Days with several overnight operations (small value exercises) are summed; the
    counterparty count and award rate come from the regular 1:15 pm operation, taken
    as the one with the latest close time.
    """
    if CACHE_RRP.exists() and not refresh:
        return _slice(_read_cache(CACHE_RRP), start, end)

    records, _ = _fetch_operations(START_DATE, _today(), "Reverse Repo")

    rows = []
    for op in records:
        award_rates = [_to_float(d.get("percentAwardRate")) for d in op.get("details", [])]
        award_rates = [r for r in award_rates if r == r]  # drop NaN
        row = {
            "date": op.get("operationDate"),
            "close_time": op.get("closeTime", ""),
            "is_term": op.get("term") == "Term",
            "accepted_bn": _to_float(op.get("totalAmtAccepted")) / 1e9,
            "submitted_bn": _to_float(op.get("totalAmtSubmitted")) / 1e9,
            "counterparties": _to_float(op.get("acceptedCpty")),
            "award_rate": award_rates[0] if award_rates else float("nan"),
        }
        for prop in op.get("propositions", []):
            kind = str(prop.get("counterpartyType", "")).lower()
            if kind:
                row[f"{kind}_bn"] = _to_float(prop.get("amtAccepted")) / 1e9
        rows.append(row)

    ops = pd.DataFrame(rows)
    ops["date"] = pd.to_datetime(ops["date"])
    overnight = ops[~ops["is_term"]]
    term = ops[ops["is_term"]]

    # Sum amounts across all overnight operations on a day.
    amount_cols = ["accepted_bn", "submitted_bn"] + [c for c in ["mmf_bn", "gse_bn", "bank_bn", "pd_bn"] if c in ops]
    daily = overnight.groupby("date")[amount_cols].sum(min_count=1)
    daily["n_ops"] = overnight.groupby("date").size()

    # Counterparties and award rate from the regular (latest) operation of the day.
    regular = overnight.sort_values(["date", "close_time"]).groupby("date").last()
    daily["counterparties"] = regular["counterparties"]
    daily["award_rate"] = regular["award_rate"]

    # Flag the handful of term RRP operations rather than mixing them in.
    daily["term_accepted_bn"] = term.groupby("date")["accepted_bn"].sum()
    daily["term_accepted_bn"] = daily["term_accepted_bn"].fillna(0.0)
    daily["has_term_op"] = daily["term_accepted_bn"] > 0

    daily = daily.add_prefix("rrp_")
    order = ["rrp_accepted_bn", "rrp_submitted_bn", "rrp_counterparties", "rrp_award_rate", "rrp_n_ops",
             "rrp_term_accepted_bn", "rrp_has_term_op"]
    order += [c for c in daily.columns if c not in order]
    daily = daily[order].sort_index()
    daily.index.name = "date"
    daily.to_csv(CACHE_RRP)
    return _slice(daily, start, end)


def fetch_repo_operations(start=START_DATE, end=None, refresh=False):
    """Daily totals of Fed repo operations (2019-2020 ops, Standing Repo Facility).

    Columns ($bn and percent): repo_on_accepted_bn, repo_on_am_accepted_bn,
    repo_on_pm_accepted_bn, repo_term_accepted_bn, repo_total_accepted_bn,
    repo_submitted_bn, repo_tsy_accepted_bn, repo_agency_accepted_bn,
    repo_mbs_accepted_bn, repo_min_bid_rate, repo_wavg_rate, repo_n_ops.
    "am" means operations closing before noon ET (the 8:30 morning SRF operations
    and the 2019 morning ops); "pm" is the 1:45 pm SRF operation.
    repo_min_bid_rate is the minimum bid rate (multiple-price auctions) or the
    offering rate (full-allotment operations from Dec 2025), lowest across the day.
    repo_wavg_rate is the accepted-amount weighted average award rate (NaN if
    nothing was accepted).
    Operations are dated by operation date, even forward-settling term operations.
    """
    if CACHE_REPO.exists() and not refresh:
        return _slice(_read_cache(CACHE_REPO), start, end)

    records, _ = _fetch_operations(START_DATE, _today(), "Repo")

    rows = []
    for op in records:
        close_time = op.get("closeTime", "") or ""
        is_term = op.get("term") == "Term"
        row = {
            "date": op.get("operationDate"),
            "is_term": is_term,
            "is_am": close_time != "" and close_time < "12:00",
            "accepted_bn": _to_float(op.get("totalAmtAccepted")) / 1e9,
            "submitted_bn": _to_float(op.get("totalAmtSubmitted")) / 1e9,
            "tsy_bn": 0.0, "agency_bn": 0.0, "mbs_bn": 0.0,
        }
        min_rates = []
        rate_x_amount = 0.0
        amount_with_rate = 0.0
        for d in op.get("details", []):
            sec = str(d.get("securityType", "")).lower()
            amt = _to_float(d.get("amtAccepted")) / 1e9
            if sec.startswith("treasury"):
                row["tsy_bn"] += amt if amt == amt else 0.0
            elif sec.startswith("agency"):
                row["agency_bn"] += amt if amt == amt else 0.0
            elif sec.startswith("mortgage"):
                row["mbs_bn"] += amt if amt == amt else 0.0
            # Minimum bid rate for auctions, offering rate for full allotment.
            floor = _to_float(d.get("minimumBidRate"))
            if floor != floor:
                floor = _to_float(d.get("percentOfferingRate"))
            if floor == floor:
                min_rates.append(floor)
            # Award rate: weighted average for auctions, offering rate otherwise.
            award = _to_float(d.get("percentWeightedAverageRate"))
            if award != award:
                award = _to_float(d.get("percentOfferingRate"))
            if amt == amt and amt > 0 and award == award:
                rate_x_amount += award * amt
                amount_with_rate += amt
        row["min_bid_rate"] = min(min_rates) if min_rates else float("nan")
        row["rate_x_amount"] = rate_x_amount
        row["amount_with_rate"] = amount_with_rate
        rows.append(row)

    ops = pd.DataFrame(rows)
    ops["date"] = pd.to_datetime(ops["date"])
    ops["on_bn"] = ops["accepted_bn"].where(~ops["is_term"], 0.0)
    ops["on_am_bn"] = ops["on_bn"].where(ops["is_am"], 0.0)
    ops["on_pm_bn"] = ops["on_bn"].where(~ops["is_am"], 0.0)
    ops["term_bn"] = ops["accepted_bn"].where(ops["is_term"], 0.0)

    g = ops.groupby("date")
    daily = pd.DataFrame({
        "repo_on_accepted_bn": g["on_bn"].sum(),
        "repo_on_am_accepted_bn": g["on_am_bn"].sum(),
        "repo_on_pm_accepted_bn": g["on_pm_bn"].sum(),
        "repo_term_accepted_bn": g["term_bn"].sum(),
        "repo_total_accepted_bn": g["accepted_bn"].sum(min_count=1),
        "repo_submitted_bn": g["submitted_bn"].sum(min_count=1),
        "repo_tsy_accepted_bn": g["tsy_bn"].sum(),
        "repo_agency_accepted_bn": g["agency_bn"].sum(),
        "repo_mbs_accepted_bn": g["mbs_bn"].sum(),
        "repo_min_bid_rate": g["min_bid_rate"].min(),
        "repo_wavg_rate": g["rate_x_amount"].sum() / g["amount_with_rate"].sum().replace(0, float("nan")),
        "repo_n_ops": g.size(),
    }).sort_index()
    daily.index.name = "date"
    daily.to_csv(CACHE_REPO)
    return _slice(daily, start, end)


# ---------------------------------------------------------------------------
# 4. SOMA Treasury holdings
# ---------------------------------------------------------------------------

def _soma_asof_dates():
    """All SOMA as-of dates, newest first, as strings."""
    try:
        data = _get_json("soma/asofdates/list.json")
    except RuntimeError as err:
        print(f"  soma as-of list failed ({err}); using the latest date only")
        data = _get_json("soma/asofdates/latest.json")
    return sorted(data.get("soma", {}).get("asOfDates", []), reverse=True)


def fetch_soma_treasury_holdings(asof=None, refresh=False):
    """SOMA Treasury holdings by CUSIP on one as-of date (latest by default).

    If asof is not itself an as-of date, the latest as-of date on or before it is used.
    Columns: asof_date, cusip, maturity_date, security_type (Bills, NotesBonds, FRNs,
    TIPS), coupon (percent), par_value ($), par_value_bn, inflation_compensation_bn,
    percent_outstanding, change_from_prior_week_bn.
    Cached as nyfed_soma_tsy_{asof}.csv. With asof=None and refresh=False, the newest
    cached file is reused if there is one.
    """
    if asof is None and not refresh:
        cached = sorted(DATA_RAW.glob("nyfed_soma_tsy_*.csv"))
        if cached:
            return pd.read_csv(cached[-1], parse_dates=["asof_date", "maturity_date"], dtype={"cusip": str})

    dates = _soma_asof_dates()
    if not dates:
        raise RuntimeError("NY Fed returned no SOMA as-of dates")
    if asof is None:
        use_date = dates[0]
    else:
        target = pd.Timestamp(asof).strftime("%Y-%m-%d")
        earlier = [d for d in dates if d <= target]
        if not earlier:
            raise ValueError(f"No SOMA as-of date on or before {target}")
        use_date = earlier[0]

    cache = DATA_RAW / f"nyfed_soma_tsy_{use_date}.csv"
    if cache.exists() and not refresh:
        return pd.read_csv(cache, parse_dates=["asof_date", "maturity_date"], dtype={"cusip": str})

    try:
        data = _get_json(f"soma/tsy/get/asof/{use_date}.json")
    except RuntimeError as err:
        print(f"  soma tsy asof failed ({err}); trying tsy/get/all/asof")
        data = _get_json(f"soma/tsy/get/all/asof/{use_date}.json")
    holdings = data.get("soma", {}).get("holdings", [])
    if not holdings:
        raise RuntimeError(f"NY Fed returned no SOMA Treasury holdings for {use_date}")

    rows = []
    for h in holdings:
        par = _to_float(h.get("parValue"))
        rows.append({
            "asof_date": h.get("asOfDate"),
            "cusip": h.get("cusip"),
            "maturity_date": h.get("maturityDate"),
            "security_type": h.get("securityType"),
            "coupon": _to_float(h.get("coupon")),
            "par_value": par,
            "par_value_bn": par / 1e9,
            "inflation_compensation_bn": _to_float(h.get("inflationCompensation")) / 1e9,
            "percent_outstanding": _to_float(h.get("percentOutstanding")),
            "change_from_prior_week_bn": _to_float(h.get("changeFromPriorWeek")) / 1e9,
        })
    df = pd.DataFrame(rows)
    df["asof_date"] = pd.to_datetime(df["asof_date"])
    df["maturity_date"] = pd.to_datetime(df["maturity_date"])
    df = df.sort_values(["maturity_date", "cusip"]).reset_index(drop=True)
    df.to_csv(cache, index=False)
    return df


# ---------------------------------------------------------------------------
# 5. Everything
# ---------------------------------------------------------------------------

def fetch_all(refresh=False):
    """Fetch (or load from cache) every NY Fed table. Returns a dict of DataFrames."""
    out = {}
    print("NY Fed reference rates...")
    out["reference_rates"] = fetch_reference_rates(refresh=refresh)
    print("NY Fed ON RRP operations...")
    out["rrp_operations"] = fetch_rrp_operations(refresh=refresh)
    print("NY Fed repo operations...")
    out["repo_operations"] = fetch_repo_operations(refresh=refresh)
    print("NY Fed SOMA Treasury holdings...")
    out["soma_treasury_holdings"] = fetch_soma_treasury_holdings(refresh=refresh)
    return out
