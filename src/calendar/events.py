"""Calendar features for each business day: turns, tax dates, the GSE cash cycle.

Everything here is known years in advance, which is the edge: a forecast can use
the calendar of the target date without any look-ahead.

Plumbing behind each flag (more in LEARNING.md):
- Month-end, quarter-end, year-end: dealers (especially foreign banks that report
  balance sheets on quarter-end snapshots) shrink repo intermediation on those
  dates, and Treasury coupon settlements land on the last day of the month.
- Mid-month (the 15th): coupon issues (3y/10y/30y) settle and coupons pay out.
- Tax dates: corporate and individual estimated taxes on Apr 15, Jun 15, Sep 15,
  Dec 15 (plus individual on Jan 15 and the April filing date) move cash from bank
  deposits into the TGA, which drains reserves.
- GSE cash cycle: Fannie Mae and Freddie Mac collect mortgage principal and
  interest from servicers in the days before the 25th, invest it (repo and ON RRP),
  then pay MBS holders on the 25th. Ginnie Mae pays on the 20th. Repo tends to be
  softer while GSE cash is in the market and firmer once it leaves.
"""
import datetime as dt

import numpy as np
import pandas as pd

from src.calendar.business_days import business_days, roll_forward

# April individual tax filing deadlines that moved away from April 15 (or the next
# business day). These are known historical facts of the tax calendar.
SPECIAL_APRIL_TAX_DAYS = {
    2020: dt.date(2020, 7, 15),   # COVID postponement
    2021: dt.date(2021, 5, 17),   # COVID postponement
}


def tax_dates(years, calendar):
    """Major federal tax due dates rolled to the next business day.

    Returns a DataFrame indexed by date with columns:
      corp_tax  - quarterly corporate estimated tax (15th of Apr, Jun, Sep, Dec)
      indiv_tax - individual estimated tax / filing date (Jan 15, Apr 15, Jun 15, Sep 15)
    """
    rows = []
    for y in years:
        for m in (4, 6, 9, 12):
            rows.append((roll_forward(dt.date(y, m, 15), calendar), "corp_tax"))
        for m in (1, 6, 9):
            rows.append((roll_forward(dt.date(y, m, 15), calendar), "indiv_tax"))
        april = SPECIAL_APRIL_TAX_DAYS.get(y, dt.date(y, 4, 15))
        rows.append((roll_forward(april, calendar), "indiv_tax"))
    df = pd.DataFrame([r for r in rows if r[0] is not None], columns=["date", "kind"])
    df = df[(df["date"] >= calendar[0]) & (df["date"] <= calendar[-1])]
    out = pd.crosstab(df["date"], df["kind"]).clip(upper=1)
    for col in ("corp_tax", "indiv_tax"):
        if col not in out:
            out[col] = 0
    return out[["corp_tax", "indiv_tax"]]


def calendar_features(calendar):
    """One row per business day with calendar flags and counters.

    `calendar` is a DatetimeIndex of business days. It should extend a little past
    the last date you need (a month is plenty) so month-ends can be identified.
    """
    cal = pd.DatetimeIndex(calendar)
    df = pd.DataFrame(index=cal)
    df.index.name = "date"
    s = cal.to_series()
    ym = cal.to_period("M")

    # Position within the month, counted in business days.
    df["bdom"] = s.groupby(ym).cumcount().values + 1
    n_in_month = s.groupby(ym).transform("count").values
    df["bdays_to_me"] = n_in_month - df["bdom"].values   # 0 on the last business day

    df["month_end"] = (df["bdays_to_me"] == 0).astype(int)
    df["quarter_end"] = (df["month_end"].astype(bool) & cal.month.isin([3, 6, 9, 12])).astype(int)
    df["year_end"] = (df["month_end"].astype(bool) & (cal.month == 12)).astype(int)
    df["month_start"] = (df["bdom"] == 1).astype(int)
    # Days just before / after a turn: repo for these trades across the turn.
    df["pre_me_1"] = (df["bdays_to_me"] == 1).astype(int)
    df["pre_me_2_5"] = df["bdays_to_me"].between(2, 4).astype(int)
    df["post_me_1"] = df["month_start"]
    df["post_qe_1"] = (df["month_start"].astype(bool) & cal.month.isin([1, 4, 7, 10])).astype(int)
    df["post_ye_1"] = (df["month_start"].astype(bool) & (cal.month == 1)).astype(int)
    df["pre_qe_1"] = (df["pre_me_1"].astype(bool) & cal.month.isin([3, 6, 9, 12])).astype(int)
    df["pre_ye_1"] = (df["pre_me_1"].astype(bool) & (cal.month == 12)).astype(int)

    # Mid-month coupon settlement: the 15th or the next business day.
    mid = set()
    for y in range(cal[0].year, cal[-1].year + 1):
        for m in range(1, 13):
            d = dt.date(y, m, 15)
            rolled = roll_forward(d, cal)
            if rolled is not None:
                mid.add(rolled)
    df["mid_month"] = cal.isin(list(mid)).astype(int)

    # Tax dates.
    taxes = tax_dates(range(cal[0].year, cal[-1].year + 1), cal)
    df = df.join(taxes).fillna({"corp_tax": 0, "indiv_tax": 0})
    df["tax_day"] = ((df["corp_tax"] + df["indiv_tax"]) > 0).astype(int)
    df[["corp_tax", "indiv_tax"]] = df[["corp_tax", "indiv_tax"]].astype(int)

    # GSE cash cycle. MBS P&I is paid on the 25th (Fannie/Freddie UMBS) and the
    # 20th (Ginnie II); following business day if not a business day.
    day = cal.day
    pay25 = set()
    pay20 = set()
    for y in range(cal[0].year, cal[-1].year + 1):
        for m in range(1, 13):
            for d, bucket in ((25, pay25), (20, pay20)):
                rolled = roll_forward(dt.date(y, m, d), cal)
                if rolled is not None:
                    bucket.add(rolled)
    df["mbs_pay_25"] = cal.isin(list(pay25)).astype(int)
    df["mbs_pay_20"] = cal.isin(list(pay20)).astype(int)
    # The window when GSE P&I cash sits in repo / ON RRP: from the 18th up to the
    # business day before the 25th payment.
    in_window = (day >= 18) & (day < 25) & ~df["mbs_pay_25"].astype(bool)
    df["gse_window"] = in_window.astype(int)

    df["dow"] = cal.dayofweek
    df["month"] = cal.month
    # Turn type as one label, useful for grouping and plotting.
    turn = np.where(df["year_end"] == 1, "year_end",
           np.where(df["quarter_end"] == 1, "quarter_end",
           np.where(df["month_end"] == 1, "month_end", "none")))
    df["turn_type"] = turn
    return df


def build_calendar(start, end):
    """Business days from start to end with all calendar features."""
    # Pad the end by two months so the last month-end is identified correctly.
    cal = business_days(start, pd.Timestamp(end) + pd.Timedelta(days=62))
    feats = calendar_features(cal)
    return feats.loc[: pd.Timestamp(end)]
