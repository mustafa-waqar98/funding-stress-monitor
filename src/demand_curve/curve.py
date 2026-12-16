"""Reserve demand curve: how money-market spreads respond to the level of reserves.

Idea: when reserves are abundant, banks do not need more of them and overnight
rates sit at or below IORB whatever the exact reserve level (the flat part of the
curve). As reserves fall, banks start to compete for them and rates rise above
IORB, faster and faster (the steep part). We measure reserves relative to the
size of the banking system (reserves / commercial bank assets, in percent), as
the NY Fed does, and also relative to nominal GDP.

Model (weekly data, week ending Wednesday, matching the H.4.1):
    spread = a + b * exp(-c * (x - shift * years_since_2019))
where x = reserves / bank assets (%), spread is the weekly median of the daily
spread excluding month-end days (bp). `shift` lets the whole curve move right
over time (banks needing more reserves for the same balance-sheet size, e.g.
because of liquidity rules and internal stress tests). With shift = 0 it is the
classic fixed curve.

The local slope (bp per 1pp of bank assets) is
    d spread / d x = -b * c * exp(-c * (x - shift * t))
which is directly comparable with the NY Fed's Reserve Demand Elasticity (bp
change in EFFR-IORB per increase in reserves equal to 1% of bank assets).

We call the curve "steep" where the slope is more negative than -1bp per pp:
another 1% of bank assets (~$260bn today) drained would lift spreads by 1bp or
more. The threshold is a judgment call, written in DECISIONS.md.
"""
import numpy as np
import pandas as pd
from scipy.optimize import curve_fit

STEEP_SLOPE = -1.0          # bp per percentage point of bank assets
T0 = pd.Timestamp("2019-01-01")
# Weeks dropped from the fit: the March-April 2020 dash for cash, when spreads
# reflected Treasury market dysfunction rather than reserve scarcity.
EXCLUDE = [("2020-03-01", "2020-04-30")]


def weekly_frame(panel, weekly):
    """Weekly medians of daily spreads (non-month-end days) joined with H.4.1 data."""
    daily = panel.copy()
    daily = daily[daily["sofr_rate"].notna() | daily["effr_rate"].notna()]
    # Drop month-end days so the weekly level reflects ordinary days.
    me = daily.index.to_series().groupby(daily.index.to_period("M")).transform("max") == daily.index.to_series()
    daily = daily[~me.values]
    cols = ["effr_iorb", "sofr_iorb", "tgcr_iorb", "tgcr_rrp", "sofr_p99_iorb"]
    # H.4.1 weeks end on Wednesday: label each day with the Wednesday ending its week.
    wk_end = daily.index + pd.to_timedelta((2 - daily.index.dayofweek) % 7, unit="D")
    w = daily[cols].groupby(wk_end).median()
    w.index.name = "date"
    out = weekly[["reserves_wkavg_bn", "reserves_wed_bn", "bank_assets_bn"]].join(w, how="inner")
    out["bank_assets_bn"] = out["bank_assets_bn"].ffill()
    out["x_assets"] = 100 * out["reserves_wkavg_bn"] / out["bank_assets_bn"]
    gdp = panel["gdp_bn"].reindex(out.index, method="ffill")
    out["x_gdp"] = 100 * out["reserves_wkavg_bn"] / gdp
    out["t"] = (out.index - T0).days / 365.25
    for a, b in EXCLUDE:
        out = out[~((out.index >= a) & (out.index <= b))]
    return out.dropna(subset=["x_assets"])


def _curve(X, a, b, c, shift):
    x, t = X
    return a + b * np.exp(-c * (x - shift * t))


def fit_curve(frame, ycol="effr_iorb", xcol="x_assets", start=None, end=None, allow_shift=True):
    """Fit the exponential curve. Returns a dict with parameters and helpers."""
    f = frame.dropna(subset=[ycol, xcol])
    if start:
        f = f[f.index >= start]
    if end:
        f = f[f.index <= end]
    x, t, y = f[xcol].values, f["t"].values, f[ycol].values
    p0 = [np.median(y), 50.0, 0.5, 0.0]
    lower = [-50, 0, 0.01, -2 if allow_shift else -1e-9]
    upper = [50, 1e5, 5, 2 if allow_shift else 1e-9]
    params, cov = curve_fit(_curve, (x, t), y, p0=p0, bounds=(lower, upper), maxfev=20000)
    a, b, c, shift = params
    resid = y - _curve((x, t), *params)
    return {
        "a": a, "b": b, "c": c, "shift": shift, "ycol": ycol, "xcol": xcol,
        "n": len(f), "rmse": float(np.sqrt(np.mean(resid ** 2))),
        "r2": float(1 - resid.var() / y.var()), "start": f.index.min(), "end": f.index.max(),
    }


def predict(fit, x, t):
    return _curve((np.asarray(x), np.asarray(t)), fit["a"], fit["b"], fit["c"], fit["shift"])


def slope(fit, x, t):
    """Local slope in bp per percentage point of x."""
    return -fit["b"] * fit["c"] * np.exp(-fit["c"] * (np.asarray(x) - fit["shift"] * np.asarray(t)))


def steep_point(fit, t, threshold=STEEP_SLOPE):
    """The x at which the slope equals `threshold` (curve is steeper to the left)."""
    # -b c exp(-c (x - s t)) = thr  ->  x = s t - ln(-thr / (b c)) / c
    return fit["shift"] * t - np.log(-threshold / (fit["b"] * fit["c"])) / fit["c"]


def rolling_slope(frame, ycol="effr_iorb", xcol="x_assets", window=104):
    """Local slope from a rolling 2-year fit with no time shift (real-time style).

    Each estimate uses only the trailing `window` weeks, so it can be compared with
    the NY Fed's real-time elasticity. Windows where the fit fails return NaN.
    """
    out = []
    idx = frame.index
    for i in range(window, len(idx) + 1, 4):
        sub = frame.iloc[i - window: i]
        try:
            fit = fit_curve(sub, ycol, xcol, allow_shift=False)
            x_now = sub[xcol].iloc[-1]
            out.append((idx[i - 1], float(slope(fit, x_now, sub["t"].iloc[-1]))))
        except Exception:
            out.append((idx[i - 1], np.nan))
    return pd.DataFrame(out, columns=["date", "slope"]).set_index("date")["slope"]


def summarize(frame, fit, reserves_now_bn, bank_assets_now_bn, t_now, projected_bn=None):
    """Where we are on the curve today and in the projection."""
    x_now = 100 * reserves_now_bn / bank_assets_now_bn
    x_star = steep_point(fit, t_now)
    res = {
        "x_now": x_now,
        "slope_now": float(slope(fit, x_now, t_now)),
        "fitted_spread_now": float(predict(fit, x_now, t_now)),
        "x_steep": float(x_star),
        "reserves_at_steep_bn": float(x_star * bank_assets_now_bn / 100),
        "cushion_bn": float(reserves_now_bn - x_star * bank_assets_now_bn / 100),
    }
    if projected_bn is not None:
        x_min = 100 * min(projected_bn) / bank_assets_now_bn
        res["x_projected_min"] = x_min
        res["slope_projected_min"] = float(slope(fit, x_min, t_now))
        res["cushion_projected_min_bn"] = float(min(projected_bn) - x_star * bank_assets_now_bn / 100)
    return res
