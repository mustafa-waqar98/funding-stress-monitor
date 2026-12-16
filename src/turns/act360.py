"""ACT/360 money-market math and SOFR futures / OIS conventions.

Conventions (CME and ISDA):
- SOFR accrues ACT/360. A fixing published for business day t applies to every
  calendar day until the next business day. So a Friday rate counts 3 days and
  the rate on Thursday 2026-12-31 counts 4 days (Fri Jan 1 is a holiday, then the
  weekend). This is why year-end prints matter so much.
- One-month SOFR futures (SR1) settle to 100 minus the arithmetic average of
  daily SOFR over the calendar month, each rate weighted by the calendar days it
  applies (non-business days take the previous business day's rate):
      average = sum(r_i * d_i) / D, where D = days in the month.
- Three-month SOFR futures (SR3) settle to 100 minus the compounded SOFR over
  the reference quarter, from the third Wednesday of the contract month
  (inclusive) to the third Wednesday of the month three months later (exclusive):
      R = [ prod(1 + r_i * d_i / 360) - 1 ] * 360 / D
- A short-dated SOFR OIS fixed rate is the same compounded formula over the
  swap's accrual period (payment lag does not change the fair rate).

Rates are in percent in the public functions (4.15 means 4.15%).
"""
import datetime as dt

import numpy as np
import pandas as pd


def accrual_days(fixing_dates, period_end):
    """Calendar days each fixing applies for, capped at `period_end` (exclusive).

    fixing_dates: sorted business days (DatetimeIndex) inside the period.
    period_end: first day NOT in the period.
    """
    fixing_dates = pd.DatetimeIndex(fixing_dates)
    nxt = list(fixing_dates[1:]) + [pd.Timestamp(period_end)]
    days = [(min(n, pd.Timestamp(period_end)) - d).days for d, n in zip(fixing_dates, nxt)]
    return np.array(days, dtype=int)


def simple_interest(rate_pct, days):
    """Interest on 1 unit at rate_pct for `days` days, ACT/360."""
    return rate_pct / 100.0 * days / 360.0


def compounded_rate(rates_pct, days):
    """Annualized compounded rate (percent) over the period, ACT/360."""
    rates = np.asarray(rates_pct, dtype=float) / 100.0
    days = np.asarray(days, dtype=float)
    growth = np.prod(1.0 + rates * days / 360.0)
    total_days = days.sum()
    return (growth - 1.0) * 360.0 / total_days * 100.0


def average_rate(rates_pct, days):
    """Calendar-day weighted arithmetic average rate (percent)."""
    rates = np.asarray(rates_pct, dtype=float)
    days = np.asarray(days, dtype=float)
    return float((rates * days).sum() / days.sum())


def third_wednesday(year, month):
    """IMM date: third Wednesday of the month."""
    first = dt.date(year, month, 1)
    shift = (2 - first.weekday()) % 7
    return pd.Timestamp(first + dt.timedelta(days=shift + 14))


def sr3_reference_period(year, month):
    """(start, end_exclusive) of the SR3 contract whose IMM month is year/month."""
    start = third_wednesday(year, month)
    end_month = month + 3
    end_year = year + (end_month - 1) // 12
    end_month = (end_month - 1) % 12 + 1
    return start, third_wednesday(end_year, end_month)


def sr1_reference_period(year, month):
    """(start, end_exclusive) of the SR1 contract for a calendar month."""
    start = pd.Timestamp(dt.date(year, month, 1))
    return start, start + pd.offsets.MonthBegin(1)


def _fixings_for_period(path, start, end, business_days):
    """Rates and accrual days for the fixings that apply inside [start, end).

    path: Series of SOFR (percent) indexed by business day, covering the period
          (realized values for the past, forecasts for the future).
    business_days: DatetimeIndex of business days that includes the period.
    The first fixing is the last business day on or before `start`, because a
    rate set before the period begins still applies on its first calendar days.
    """
    bd = pd.DatetimeIndex(business_days)
    first_pos = bd.searchsorted(pd.Timestamp(start), side="right") - 1
    inside = bd[(bd > pd.Timestamp(start)) & (bd < pd.Timestamp(end))]
    fixings = bd[[first_pos]].append(inside)
    # accrual for the first fixing starts at `start`, not at the fixing date
    days = accrual_days(fixings, end)
    days[0] = ((inside[0] if len(inside) else pd.Timestamp(end)) - pd.Timestamp(start)).days
    rates = path.reindex(fixings)
    if rates.isna().any():
        missing = rates[rates.isna()].index.date.tolist()
        raise ValueError(f"missing SOFR values for {missing[:5]}")
    return rates.values, days, fixings


def sr1_fair_value(path, year, month, business_days):
    """Fair price of the one-month SOFR future for year/month."""
    start, end = sr1_reference_period(year, month)
    rates, days, _ = _fixings_for_period(path, start, end, business_days)
    return 100.0 - average_rate(rates, days)


def sr3_fair_value(path, year, month, business_days):
    """Fair price of the three-month SOFR future whose IMM start is year/month."""
    start, end = sr3_reference_period(year, month)
    rates, days, _ = _fixings_for_period(path, start, end, business_days)
    return 100.0 - compounded_rate(rates, days)


def ois_fair_rate(path, start, end, business_days):
    """Fair fixed rate (percent) of a SOFR OIS accruing from start to end."""
    rates, days, _ = _fixings_for_period(path, start, end, business_days)
    return compounded_rate(rates, days)


def turn_weight(turn_date, period_start, period_end, business_days):
    """Calendar days the turn fixing applies, divided by days in the period.

    The turn premium x bp moves an arithmetic average by about x * weight bp.
    For a compounded rate the effect is the same to first order.
    """
    bd = pd.DatetimeIndex(business_days)
    pos = bd.searchsorted(pd.Timestamp(turn_date))
    nxt = bd[pos + 1] if pos + 1 < len(bd) else pd.Timestamp(period_end)
    days_turn = (min(nxt, pd.Timestamp(period_end)) - pd.Timestamp(turn_date)).days
    total = (pd.Timestamp(period_end) - pd.Timestamp(period_start)).days
    return days_turn / total
