"""Tests for the business-day calendar and the calendar features."""
import datetime as dt

import pandas as pd

from src.calendar.business_days import business_days, holidays, add_business_days, future_business_days
from src.calendar.events import build_calendar


def test_saturday_holiday_not_moved_to_friday():
    # 2021-12-31 was a Friday; New Year's Day 2022 fell on a Saturday.
    # The bond market and the Fed were open on Dec 31.
    days = business_days("2021-12-27", "2022-01-07")
    assert pd.Timestamp("2021-12-31") in days


def test_sunday_holiday_moves_to_monday():
    # Juneteenth 2022 was a Sunday, observed Monday June 20.
    assert dt.date(2022, 6, 20) in holidays(2022)
    assert pd.Timestamp("2022-06-20") not in business_days("2022-06-13", "2022-06-24")


def test_good_friday_and_thanksgiving():
    assert dt.date(2027, 3, 26) in holidays(2027)      # Good Friday 2027
    assert dt.date(2026, 11, 26) in holidays(2026)     # Thanksgiving 2026


def test_year_end_2026_turn_spans_four_days():
    days = business_days("2026-12-28", "2027-01-08")
    pos = days.get_loc(pd.Timestamp("2026-12-31"))
    assert days[pos + 1] == pd.Timestamp("2027-01-04")  # Jan 1 holiday, then weekend


def test_month_end_flags():
    cal = build_calendar("2026-01-01", "2027-03-31")
    me = cal.index[cal["month_end"] == 1]
    assert pd.Timestamp("2026-12-31") in me
    assert pd.Timestamp("2027-02-26") in me           # Feb 27-28 2027 are a weekend
    assert cal.loc["2026-12-31", "year_end"] == 1
    assert cal.loc["2026-09-30", "quarter_end"] == 1
    assert cal.loc["2026-10-30", "quarter_end"] == 0
    # exactly one month-end per month
    assert cal.groupby(cal.index.to_period("M"))["month_end"].sum().eq(1).all()


def test_tax_dates_roll_forward():
    cal = build_calendar("2026-01-01", "2027-03-31")
    # 2026-03-15 is a Sunday but March is not a corporate tax month; Jun 15 2026 is a Monday
    assert cal.loc["2026-06-15", "corp_tax"] == 1
    assert cal.loc["2026-12-15", "corp_tax"] == 1
    # 2027-01-15 is a Friday: individual estimated taxes
    assert cal.loc["2027-01-15", "indiv_tax"] == 1


def test_mbs_payment_day_rolls_forward():
    cal = build_calendar("2026-01-01", "2027-03-31")
    # Dec 25 2026 is a holiday and then a weekend: pay date is Monday Dec 28
    assert cal.loc["2026-12-28", "mbs_pay_25"] == 1
    assert cal.loc["2026-12-24", "gse_window"] == 1


def test_add_business_days():
    assert add_business_days("2026-12-31", 1) == pd.Timestamp("2027-01-04")
    assert add_business_days("2027-01-04", -1) == pd.Timestamp("2026-12-31")
    nxt = future_business_days("2026-12-15", 3)
    assert list(nxt) == [pd.Timestamp(x) for x in ("2026-12-16", "2026-12-17", "2026-12-18")]


def test_rule_matches_sofr_publication_history():
    """The rule must reproduce the days SOFR was actually published (needs the cached NY Fed data)."""
    import pytest
    from src.config import DATA_RAW
    path = DATA_RAW / "nyfed_reference_rates.csv"
    if not path.exists():
        pytest.skip("NY Fed data not downloaded")
    sofr = pd.read_csv(path, parse_dates=["date"]).set_index("date")["sofr_rate"].dropna().index
    rule = business_days(sofr[0], sofr[-1])
    assert list(sofr.difference(rule)) == []
    # the only rule day without a SOFR print is the 2018-12-05 national day of mourning
    assert [str(d.date()) for d in rule.difference(sofr)] == ["2018-12-05"]
