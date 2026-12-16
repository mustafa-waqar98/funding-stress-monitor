"""US government securities business days.

SOFR, TGCR and BGCR are published for every day the US government securities
market is open (SIFMA's recommendation). That is weekdays minus US federal
holidays and Good Friday. Two details matter:

- A holiday on a Sunday is observed on the Monday.
- A holiday on a Saturday: SIFMA closes the bond market on the Friday before for
  Independence Day, Christmas and Juneteenth (2020-07-03, 2021-12-24,
  2026-07-03 had no SOFR), but NOT for New Year's Day or Veterans Day (Friday
  2021-12-31 and 2023-11-10 were normal business days). pandas'
  USFederalHolidayCalendar always moves to Friday, so we build our own list.
  This rule reproduces every SOFR publication date from 2018-04 to 2026-12
  except the one-off closure for President Bush's funeral (2018-12-05).
- Good Friday: SIFMA usually recommends a full close. In some years when it
  coincided with the monthly jobs report it recommended an early close
  instead, and SOFR was published. For history we use the dates SOFR was
  actually published, so this only matters for the future.
"""
import datetime as dt

import pandas as pd


def _nth_weekday(year, month, weekday, n):
    """The n-th given weekday (Mon=0) of a month. n=-1 means the last one."""
    if n > 0:
        first = dt.date(year, month, 1)
        shift = (weekday - first.weekday()) % 7
        return first + dt.timedelta(days=shift + 7 * (n - 1))
    # last weekday of the month
    if month == 12:
        last = dt.date(year, 12, 31)
    else:
        last = dt.date(year, month + 1, 1) - dt.timedelta(days=1)
    shift = (last.weekday() - weekday) % 7
    return last - dt.timedelta(days=shift)


def _easter(year):
    """Gregorian Easter Sunday (anonymous Gregorian algorithm)."""
    a = year % 19
    b, c = divmod(year, 100)
    d, e = divmod(b, 4)
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = divmod(c, 4)
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = ((h + l - 7 * m + 114) % 31) + 1
    return dt.date(year, month, day)


def _observed(day, saturday_to_friday=True):
    """Sunday holidays move to Monday. Saturday holidays move to Friday only
    when saturday_to_friday is True (see the module docstring)."""
    if day.weekday() == 6:
        return day + dt.timedelta(days=1)
    if day.weekday() == 5:
        return day - dt.timedelta(days=1) if saturday_to_friday else None
    return day


def holidays(year):
    """Bond market / Federal Reserve holidays for one year, as a set of dates."""
    days = [
        _observed(dt.date(year, 1, 1), False),      # New Year's Day
        _nth_weekday(year, 1, 0, 3),                # Martin Luther King Jr. Day
        _nth_weekday(year, 2, 0, 3),                # Presidents Day
        _easter(year) - dt.timedelta(days=2),       # Good Friday (SIFMA)
        _nth_weekday(year, 5, 0, -1),               # Memorial Day
        _observed(dt.date(year, 7, 4)),             # Independence Day
        _nth_weekday(year, 9, 0, 1),                # Labor Day
        _nth_weekday(year, 10, 0, 2),               # Columbus Day
        _observed(dt.date(year, 11, 11), False),    # Veterans Day
        _nth_weekday(year, 11, 3, 4),               # Thanksgiving
        _observed(dt.date(year, 12, 25)),           # Christmas
    ]
    if year >= 2022:
        days.append(_observed(dt.date(year, 6, 19)))  # Juneteenth
    return {d for d in days if d is not None}


def business_days(start, end):
    """Rule-based business days between start and end inclusive (DatetimeIndex)."""
    start = pd.Timestamp(start)
    end = pd.Timestamp(end)
    hol = set()
    for y in range(start.year, end.year + 1):
        hol |= holidays(y)
    days = pd.bdate_range(start, end)
    keep = [d for d in days if d.date() not in hol]
    return pd.DatetimeIndex(keep, name="date")


def future_business_days(after, n):
    """The next n business days strictly after `after`."""
    after = pd.Timestamp(after)
    # 2 calendar days per business day is always enough room
    days = business_days(after + pd.Timedelta(days=1), after + pd.Timedelta(days=3 * n + 30))
    return days[:n]


def add_business_days(day, n, calendar=None):
    """Move n business days forward (n > 0) or back (n < 0) from `day`."""
    day = pd.Timestamp(day)
    if calendar is None:
        calendar = business_days(day - pd.Timedelta(days=3 * abs(n) + 30),
                                 day + pd.Timedelta(days=3 * abs(n) + 30))
    pos = calendar.searchsorted(day)
    if n >= 0 and (pos >= len(calendar) or calendar[pos] != day):
        pos -= 1  # day itself is not a business day; count from the one before
    return calendar[pos + n]


def roll_forward(day, calendar):
    """Next business day on or after `day` (the 'following' convention).

    Returns None if `day` is past the end of the calendar.
    """
    pos = calendar.searchsorted(pd.Timestamp(day))
    if pos >= len(calendar):
        return None
    return calendar[pos]
