"""FRED downloads: administered rates, H.4.1 balance sheet, bank assets, GDP.

Also downloads the New York Fed's Reserve Demand Elasticity (RDE) estimates, which
are not on FRED but sit naturally next to the reserves data.

Usage (from the repo root):
    from src.data.fred import fetch_series, fetch_all, fetch_nyfed_rde
    data = fetch_all()            # uses cached CSVs in data/raw where they exist
    data = fetch_all(refresh=True)  # re-downloads everything

Units: rates are in percent. Every balance sheet / dollar amount is converted to
billions of dollars and the column name ends in `_bn` to make that obvious.

Vintages: we ask FRED for the latest vintage (the API's realtime defaults), so
revised series such as GDP and bank assets show today's numbers, not what was known
at the time. The `release_date` columns approximate when each observation was first
published so downstream code can lag features and avoid look-ahead.

The FRED API key is never printed, logged or written. Error messages have the key
scrubbed before they are raised.
"""
import os
import re
import time
from io import StringIO

import pandas as pd
import requests

from src.config import DATA_RAW, START_DATE, USER_AGENT, fred_api_key

FRED_API_URL = "https://api.stlouisfed.org/fred/series/observations"
FRED_CSV_URL = "https://fred.stlouisfed.org/graph/fredgraph.csv"

NYFED_RDE_CSV_URL = (
    "https://www.newyorkfed.org/medialibrary/research/interactives/data/elasticity/"
    "elasticity-data.csv"
)

# Our column name -> FRED series. `scale` converts the FRED units into ours:
# H.4.1 items are published in millions of dollars, so scale = 0.001 gives billions.
# `group` says which output frame the column ends up in.
# All ids below were checked against the FRED series endpoint on 2026-12-15.
SERIES = {
    # --- Administered and market rates (daily, percent) ---
    "iorb_only": {"id": "IORB", "units": "percent", "freq": "daily", "scale": 1.0, "group": "daily",
                  "desc": "Interest rate on reserve balances, from 2021-07-29"},
    "ioer": {"id": "IOER", "units": "percent", "freq": "daily", "scale": 1.0, "group": "daily",
             "desc": "Interest rate on excess reserves, discontinued 2021-07-28"},
    "rrp_rate": {"id": "RRPONTSYAWARD", "units": "percent", "freq": "daily", "scale": 1.0, "group": "daily",
                 "desc": "ON RRP award rate (FRED leaves it blank on days with no take-up)"},
    "target_upper": {"id": "DFEDTARU", "units": "percent", "freq": "daily", "scale": 1.0, "group": "daily",
                     "desc": "Fed funds target range, upper limit"},
    "target_lower": {"id": "DFEDTARL", "units": "percent", "freq": "daily", "scale": 1.0, "group": "daily",
                     "desc": "Fed funds target range, lower limit"},
    "rrp_volume_bn": {"id": "RRPONTSYD", "units": "$bn", "freq": "daily", "scale": 1.0, "group": "daily",
                      "desc": "ON RRP take-up (Treasuries sold by the Fed), already in $bn"},
    "effr_fred": {"id": "DFF", "units": "percent", "freq": "daily", "scale": 1.0, "group": "daily",
                  "desc": "Effective fed funds rate (cross-check only; NY Fed is the primary source)"},
    "sofr_fred": {"id": "SOFR", "units": "percent", "freq": "daily", "scale": 1.0, "group": "daily",
                  "desc": "SOFR (cross-check only; NY Fed is the primary source)"},

    # --- H.4.1, liabilities side (weekly, Wednesday dated, $mn -> $bn) ---
    "reserves_wed_bn": {"id": "WRBWFRBL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                        "desc": "Reserve balances with F.R. Banks, Wednesday level"},
    "reserves_wkavg_bn": {"id": "WRESBAL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                          "desc": "Reserve balances with F.R. Banks, week average"},
    "tga_wed_bn": {"id": "WDTGAL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                   "desc": "Treasury General Account, Wednesday level"},
    "tga_wkavg_bn": {"id": "WTREGEN", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                     "desc": "Treasury General Account, week average"},
    "rrp_wed_bn": {"id": "WLRRAL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                   "desc": "Reverse repos, total, Wednesday level"},
    "rrp_others_wed_bn": {"id": "WLRRAOL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                          "desc": "Reverse repos with others (mostly ON RRP), Wednesday level"},
    "rrp_foreign_wed_bn": {"id": "WLRRAFOIAL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                           "desc": "Reverse repos with foreign official and international accounts, Wednesday level"},
    "rrp_wkavg_bn": {"id": "WLRRAA", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                     "desc": "Reverse repos, total, week average"},
    "rrp_foreign_wkavg_bn": {"id": "WREPOFOR", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                             "desc": "Reverse repos with foreign official accounts, week average"},
    "currency_wed_bn": {"id": "WCICL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                        "desc": "Currency in circulation, Wednesday level"},
    "currency_wkavg_bn": {"id": "WCURCIR", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                          "desc": "Currency in circulation, week average"},
    # Careful: WLODLL ("Other deposits held by depository institutions") is actually
    # reserves again (same value as WRBWFRBL). WLODL is the GSE / DMU / other line.
    "fed_notes_wed_bn": {"id": "WLFN", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                         "desc": "Federal Reserve notes net of F.R. Bank holdings (the Fed's own liability; currency in circulation also includes Treasury coin), Wednesday level"},
    "other_deposits_wed_bn": {"id": "WLODL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                              "desc": "Deposits: other (GSEs, designated FMUs, international orgs), Wednesday level"},
    "nonreserve_deposits_wed_bn": {"id": "WOFDRBORBL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                                   "desc": "All deposits with F.R. Banks other than reserve balances (TGA + foreign official + other), Wednesday level"},
    "term_deposits_wed_bn": {"id": "TERMT", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                             "desc": "Term deposits held by depository institutions, Wednesday level"},
    "other_liab_wed_bn": {"id": "WLAD", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                          "desc": "Other liabilities and accrued dividends (includes earnings remittances due), Wednesday level"},
    "earnings_remit_wed_bn": {"id": "RESPPLLOPNWW", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                              "desc": "Earnings remittances due to Treasury (negative = deferred asset), Wednesday level"},
    "total_liab_wed_bn": {"id": "WLTLECL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                          "desc": "Total liabilities (less eliminations from consolidation), Wednesday level"},
    "capital_wed_bn": {"id": "WCTCL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                       "desc": "Total capital, Wednesday level"},

    # --- H.4.1, assets side ---
    "total_assets_wed_bn": {"id": "WALCL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                            "desc": "Total assets, Wednesday level"},
    "securities_wed_bn": {"id": "WSHOSHO", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                          "desc": "Securities held outright, Wednesday level"},
    "treasuries_wed_bn": {"id": "WSHOTSL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                          "desc": "Treasury securities held outright, Wednesday level"},
    "bills_wed_bn": {"id": "WSHOBL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                     "desc": "Treasury bills held outright, Wednesday level"},
    "mbs_wed_bn": {"id": "WSHOMCB", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                   "desc": "Agency MBS held outright, Wednesday level"},
    "repo_assets_wed_bn": {"id": "WORAL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                           "desc": "Repurchase agreements on the asset side (SRF, FIMA repo), Wednesday level"},
    "loans_wed_bn": {"id": "WLCFLL", "units": "$mn", "freq": "weekly", "scale": 0.001, "group": "weekly",
                     "desc": "Loans (discount window and facilities), Wednesday level"},

    # --- H.8 bank assets (weekly, week ending Wednesday, already $bn) ---
    "bank_assets_bn": {"id": "TLAACBW027SBOG", "units": "$bn", "freq": "weekly", "scale": 1.0, "group": "weekly",
                       "desc": "Total assets, all commercial banks (H.8, SA)"},

    # --- GDP (quarterly, $bn SAAR) ---
    "gdp_bn": {"id": "GDP", "units": "$bn SAAR", "freq": "quarterly", "scale": 1.0, "group": "quarterly",
               "desc": "Nominal GDP, seasonally adjusted annual rate"},
}

# Publication lags used for the release_date columns (approximations, see SOURCES_fred.md).
H41_RELEASE_LAG_DAYS = 1   # H.4.1: Thursday 4:30pm ET for the week ending Wednesday
H8_RELEASE_LAG_DAYS = 9    # H.8: Friday of the following week for the week ending Wednesday
GDP_RELEASE_LAG_DAYS = 30  # BEA advance estimate: roughly a month after quarter end

_session = requests.Session()
_session.headers.update({"User-Agent": USER_AGENT})


# ---------------------------------------------------------------------------
# API key handling and error scrubbing
# ---------------------------------------------------------------------------

def _looks_like_fred_key(key):
    """FRED keys are 32 lower-case alphanumeric characters."""
    return bool(key) and len(key) == 32 and key.isalnum() and key == key.lower()


def _api_key():
    """Return a usable FRED key, or None.

    config.fred_api_key() prefers the FRED_API_KEY environment variable. On this
    machine that variable has held a malformed value while .env held a good key,
    so if the first answer is malformed we look at .env on its own.
    """
    key = fred_api_key()
    if _looks_like_fred_key(key):
        return key
    saved = os.environ.pop("FRED_API_KEY", None)
    try:
        key = fred_api_key()
    finally:
        if saved is not None:
            os.environ["FRED_API_KEY"] = saved
    return key if _looks_like_fred_key(key) else None


def _scrub(text, key):
    """Remove the API key (and any api_key=... query parameter) from a message."""
    text = str(text)
    if key:
        text = text.replace(key, "***")
    return re.sub(r"api_key=[^&\s'\"]+", "api_key=***", text)


def _get(url, params, key=None, tries=3):
    """GET with a few retries. Raises RuntimeError with the key scrubbed out."""
    last_error = None
    for attempt in range(tries):
        try:
            response = _session.get(url, params=params, timeout=60)
            if response.status_code == 200:
                return response
            # Don't call raise_for_status(): its message includes the full URL.
            detail = ""
            try:
                detail = response.json().get("error_message", "")
            except ValueError:
                pass
            last_error = f"HTTP {response.status_code} {detail}".strip()
            if response.status_code in (400, 404):
                break  # bad series id or bad key: retrying won't help
        except requests.RequestException as exc:
            last_error = f"{type(exc).__name__}: {exc}"
        time.sleep(2 * (attempt + 1))
    raise RuntimeError(_scrub(last_error, key))


# ---------------------------------------------------------------------------
# Single-series download with caching
# ---------------------------------------------------------------------------

def _from_api(series_id, start, key):
    """Download one series from the FRED API (latest vintage)."""
    params = {
        "series_id": series_id,
        "api_key": key,
        "file_type": "json",
        "observation_start": start,
    }
    observations = _get(FRED_API_URL, params, key=key).json()["observations"]
    frame = pd.DataFrame(observations, columns=["date", "value"])
    # FRED marks missing values with "."
    values = pd.to_numeric(frame["value"], errors="coerce")
    return pd.Series(values.values, index=pd.to_datetime(frame["date"]), name=series_id)


def _from_csv(series_id, start):
    """Download one series from FRED's keyless CSV endpoint."""
    response = _get(FRED_CSV_URL, {"id": series_id, "cosd": start})
    frame = pd.read_csv(StringIO(response.text))
    # The date column has been called both DATE and observation_date over the years.
    frame = frame.rename(columns={frame.columns[0]: "date"})
    values = pd.to_numeric(frame[series_id], errors="coerce")
    series = pd.Series(values.values, index=pd.to_datetime(frame["date"]), name=series_id)
    return series[series.index >= pd.Timestamp(start)]


def fetch_series(series_id, start=START_DATE, refresh=False):
    """Return one FRED series as a float pd.Series indexed by date, in FRED's own units.

    Cached to data/raw/fred_{series_id}.csv. Uses the API when a key is available,
    otherwise (or if the API call fails) the keyless fredgraph CSV. Missing values
    are NaN. The cache holds whatever was downloaded last; the returned series is
    filtered to dates >= start.
    """
    cache = DATA_RAW / f"fred_{series_id}.csv"
    if cache.exists() and not refresh:
        cached = pd.read_csv(cache, parse_dates=["date"], index_col="date")["value"]
        cached.name = series_id
        return cached[cached.index >= pd.Timestamp(start)]

    key = _api_key()
    series = None
    if key:
        try:
            series = _from_api(series_id, start, key)
        except Exception as exc:  # fall back to the CSV endpoint
            print(f"  FRED API failed for {series_id} ({_scrub(exc, key)}); trying keyless CSV")
    if series is None:
        series = _from_csv(series_id, start)

    series = series.sort_index()
    series.rename_axis("date").rename("value").to_csv(cache, header=True)
    return series


# ---------------------------------------------------------------------------
# Assemble the daily, weekly and quarterly frames
# ---------------------------------------------------------------------------

def _fetch_group(group, refresh):
    """Download every SERIES entry in a group, scaled to our units, as one DataFrame."""
    columns = {}
    for name, spec in SERIES.items():
        if spec["group"] != group:
            continue
        columns[name] = fetch_series(spec["id"], refresh=refresh) * spec["scale"]
    return pd.DataFrame(columns).sort_index()


def _build_daily(refresh):
    daily = _fetch_group("daily", refresh)

    # One policy-rate column for the whole sample: IOER until 2021-07-28, IORB from
    # 2021-07-29 (the two series do not overlap).
    daily["iorb"] = daily["iorb_only"].combine_first(daily["ioer"])
    daily = daily.drop(columns=["iorb_only", "ioer"])

    # Several FRED rate series are "daily, 7-day" (weekends included). Keep weekdays
    # only; market holidays stay in with NaN for SOFR / RRP volume.
    daily = daily[daily.index.dayofweek < 5]
    daily = daily[daily.index >= pd.Timestamp(START_DATE)]
    daily.index.name = "date"
    order = ["iorb", "rrp_rate", "target_upper", "target_lower", "rrp_volume_bn", "effr_fred", "sofr_fred"]
    return daily[order]


def _build_weekly(refresh):
    weekly = _fetch_group("weekly", refresh)

    # Everything is dated on the Wednesday that ends the statement week. H.8 bank
    # assets use the same week-ending-Wednesday convention, so it lines up directly.
    weekly = weekly[weekly.index.dayofweek == 2]
    weekly.index.name = "date"

    # H.4.1 is released Thursday 4:30pm ET for the week ending Wednesday. When the
    # Thursday is a federal holiday it slips a day; a flat +1 day is close enough.
    weekly["release_date"] = weekly.index + pd.Timedelta(days=H41_RELEASE_LAG_DAYS)
    # H.8 is released on Friday of the following week (about 9 days after the
    # Wednesday). Only defined where we have a bank assets number.
    weekly["bank_assets_release_date"] = (weekly.index + pd.Timedelta(days=H8_RELEASE_LAG_DAYS)).where(
        weekly["bank_assets_bn"].notna()
    )
    # Drop trailing weeks where only bank assets exist (shouldn't happen, H.8 lags H.4.1).
    weekly = weekly[weekly["reserves_wed_bn"].notna() | weekly["bank_assets_bn"].notna()]
    return weekly


def _build_quarterly(refresh):
    quarterly = _fetch_group("quarterly", refresh)
    quarterly.index.name = "date"  # FRED dates quarters by their first day
    quarter_end = quarterly.index + pd.offsets.QuarterEnd(0)
    # BEA's advance estimate comes out about a month after quarter end. Values are
    # the latest vintage, so later revisions are already baked in.
    quarterly["release_date"] = quarter_end + pd.Timedelta(days=GDP_RELEASE_LAG_DAYS)
    return quarterly


def fetch_all(refresh=False):
    """Return {'daily': df, 'weekly': df, 'quarterly': df} built from FRED.

    daily:     iorb, rrp_rate, target_upper, target_lower (percent), rrp_volume_bn,
               effr_fred, sofr_fred. Weekdays from START_DATE.
    weekly:    H.4.1 items in $bn on Wednesday dates (see SERIES), bank_assets_bn,
               release_date (H.4.1) and bank_assets_release_date (H.8).
    quarterly: gdp_bn (SAAR) dated at quarter start, release_date.
    """
    return {
        "daily": _build_daily(refresh),
        "weekly": _build_weekly(refresh),
        "quarterly": _build_quarterly(refresh),
    }


# ---------------------------------------------------------------------------
# New York Fed Reserve Demand Elasticity
# ---------------------------------------------------------------------------

def _third_thursday(year, month):
    first = pd.Timestamp(year=year, month=month, day=1)
    first_thursday = first + pd.Timedelta(days=(3 - first.dayofweek) % 7)
    return first_thursday + pd.Timedelta(weeks=2)


def _next_rde_release(date):
    """First third-Thursday-of-the-month strictly after `date` (approximate release)."""
    candidate = _third_thursday(date.year, date.month)
    if candidate <= date:
        nxt = date + pd.offsets.MonthBegin(1)
        candidate = _third_thursday(nxt.year, nxt.month)
    return candidate


def fetch_nyfed_rde(refresh=False):
    """Return the NY Fed's real-time Reserve Demand Elasticity estimates.

    Source: https://www.newyorkfed.org/research/reserve-demand-elasticity (the CSV
    behind the interactive chart). Units: basis points change in (EFFR - IORB) for an
    increase in reserves equal to 1% of commercial bank assets. Estimates are run
    every five business days, each using only data available on that day.

    Columns: rde_p50 (median), rde_p2_5, rde_p16, rde_p84, rde_p97_5, and
    release_date_approx = next third Thursday after the estimate date (the stated
    release schedule; releases slip when that Thursday is in an FOMC blackout).
    Cached to data/raw/nyfed_rde.csv.
    """
    cache = DATA_RAW / "nyfed_rde.csv"
    if cache.exists() and not refresh:
        return pd.read_csv(cache, parse_dates=["date", "release_date_approx"], index_col="date")

    response = _get(NYFED_RDE_CSV_URL, params=None)
    raw = pd.read_csv(StringIO(response.text))
    rename = {
        "Date": "date",
        "Elasticity - 50th percentile (main)": "rde_p50",
        "Elasticity - 2.5th percentile": "rde_p2_5",
        "Elasticity - 16th percentile": "rde_p16",
        "Elasticity - 84th percentile": "rde_p84",
        "Elasticity - 97.5th percentile": "rde_p97_5",
    }
    missing = set(rename) - set(raw.columns)
    if missing:
        raise RuntimeError(f"NY Fed RDE file layout changed; missing columns {sorted(missing)}")
    rde = raw.rename(columns=rename)[list(rename.values())]
    rde["date"] = pd.to_datetime(rde["date"], format="%m/%d/%Y")
    rde = rde.set_index("date").sort_index()
    rde = rde[["rde_p50", "rde_p2_5", "rde_p16", "rde_p84", "rde_p97_5"]]
    rde["release_date_approx"] = [_next_rde_release(d) for d in rde.index]
    rde.to_csv(cache)
    return rde


if __name__ == "__main__":
    data = fetch_all(refresh=True)
    for name, frame in data.items():
        print(f"{name}: {frame.shape}, {frame.index.min().date()} to {frame.index.max().date()}")
    rde = fetch_nyfed_rde(refresh=True)
    print(f"nyfed_rde: {rde.shape}, {rde.index.min().date()} to {rde.index.max().date()}")
