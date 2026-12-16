"""Project the TGA and reserves day by day over the next three months.

TGA:
    TGA(T) = TGA(t) + sum over days d in (t, T] of [ net_debt(d) + primary(d) ]
  net_debt(d) = Treasury cash raised minus redeemed on d. Comes from the
                settlement calendar (src/calendar/settlement.py): announced
                auctions, rolled-forward regular auctions, and maturities.
  primary(d)  = all other Treasury cash flows: taxes in, spending out. Forecast
                with a calendar regression trained on the Daily Treasury
                Statement (DTS) over the 3 years before the origin: day-of-month
                effects (Social Security on the 3rd and Wednesdays, Medicare and
                military pay on the 1st, interest on the 15th and month-end),
                tax dates by month, and month-of-year.

Reserves (from the balance sheet identity, everything else held fixed):
    R(T) = R(t) - [TGA(T) - TGA(t)] - [RRP(T) - RRP(t)] + Fed asset purchases
           - currency growth
  Assumptions (DECISIONS.md D5, D10):
    ON RRP stays at its latest level (it is close to zero; no buffer left);
    reserve management purchases add $10bn per month, spread evenly over
    business days (scenarios $0 and $40bn); MBS paydowns reinvested into bills
    leave the balance sheet size unchanged; currency grows at its trailing
    52-week pace.
"""
import numpy as np
import pandas as pd
import statsmodels.api as sm

RMP_PER_MONTH_BN = 10.0


def primary_design(calendar):
    """Calendar regressors for the daily primary (non-debt) Treasury cash flow."""
    c = calendar
    X = pd.DataFrame(index=c.index)
    day = c.index.day
    # Calendar-day effects: large fixed payment dates.
    X["first_bd"] = (c["bdom"] == 1).astype(float)          # Medicare, military pay, SSI
    X["day_2_4"] = ((day >= 2) & (day <= 4) & (c["bdom"] <= 3)).astype(float)  # Social Security on the 3rd
    X["wed_ss"] = ((c.index.dayofweek == 2) & (day >= 8) & (day <= 28)).astype(float)  # SS Wednesdays
    X["mid_month"] = c["mid_month"].astype(float)          # coupon interest, withholding deposits
    X["month_end"] = c["month_end"].astype(float)          # coupon interest
    X["bdays_to_me_le2"] = (c["bdays_to_me"].between(1, 2)).astype(float)
    # Tax dates by type and month (corporate taxes are large in Apr/Jun/Sep/Dec,
    # the April filing date dwarfs everything).
    X["corp_tax"] = c["corp_tax"].astype(float)
    X["april_tax"] = ((c["indiv_tax"] == 1) & (c.index.month.isin([4, 5, 7]))).astype(float)
    X["indiv_est_tax"] = ((c["indiv_tax"] == 1) & (c.index.month.isin([1, 6, 9]))).astype(float)
    # The days after the April deadline also bring in large receipts.
    apr = (c.index.month == 4) & (day > 15) & (day <= 30)
    X["april_after"] = apr.astype(float)
    # Month-of-year level shifts.
    for m in range(2, 13):
        X[f"m{m}"] = (c.index.month == m).astype(float)
    return X


def fit_primary_model(primary, calendar, end, years=3):
    """OLS of the daily primary flow on calendar regressors, using data before `end`."""
    start = pd.Timestamp(end) - pd.DateOffset(years=years)
    y = primary[(primary.index >= start) & (primary.index < pd.Timestamp(end))].dropna()
    X = primary_design(calendar).reindex(y.index)
    X = sm.add_constant(X, has_constant="add")
    keep = X.notna().all(axis=1)
    return sm.OLS(y[keep], X[keep]).fit()


def predict_primary(model, calendar, dates):
    X = sm.add_constant(primary_design(calendar).reindex(dates), has_constant="add")
    X = X[model.params.index]
    return pd.Series(X.values @ model.params.values, index=dates)


def project_tga(tga_last, origin, dates, net_debt, primary_pred):
    """Cumulate projected flows from the last known TGA (close of the origin's previous day).

    dates: future business days to project (should start right after the last
           known TGA date).
    net_debt, primary_pred: Series indexed by date ($bn).
    """
    flows = net_debt.reindex(dates).fillna(0.0) + primary_pred.reindex(dates).fillna(0.0)
    return tga_last + flows.cumsum()


def project_tga_financed(tga_last, dates, settlement, primary_pred):
    """TGA path with a financing rule after the announced window.

    Within the window covered by announced auctions, flows are exact (announced
    sizes). Beyond it, Treasury sizes bill auctions to fund its deficit: on each
    projected bill settlement day the net bill issuance absorbs all the
    projected flows since the previous bill day, so the TGA returns to its level
    at the end of the announced window on bill days and moves with taxes,
    spending and coupon settlements in between. (Holding bill sizes constant
    instead under-projects borrowing by about the deficit, roughly $150bn a
    month; see RESULTS.md.)
    """
    until = settlement.attrs.get("announced_until", dates[0])
    flows = (settlement["net_cash"].reindex(dates).fillna(0.0)
             + primary_pred.reindex(dates).fillna(0.0))
    bill_day = settlement["bill_day"].reindex(dates).fillna(0).astype(bool)
    adj = pd.Series(0.0, index=dates)
    gap = 0.0
    for d in dates:
        if d <= until:
            continue
        gap += flows[d]
        if bill_day[d]:
            adj[d] = -gap
            gap = 0.0
    path = tga_last + (flows + adj).cumsum()
    return path, adj


def project_reserves(reserves_now, tga_now, tga_path, rrp_now=0.0, rrp_path=None,
                     rmp_per_month=RMP_PER_MONTH_BN, currency_growth_per_day=0.0):
    """Reserves path from the identity under the stated assumptions ($bn)."""
    dates = tga_path.index
    k = np.arange(1, len(dates) + 1)
    rrp_path = pd.Series(rrp_now, index=dates) if rrp_path is None else rrp_path.reindex(dates)
    purchases = rmp_per_month * 12 / 252 * k          # spread evenly over business days
    currency = currency_growth_per_day * k
    out = reserves_now - (tga_path - tga_now) - (rrp_path - rrp_now) + purchases - currency
    return out
