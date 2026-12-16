"""Backtest of the desk-note trade: lend 1-week GC across each turn at fair value + X.

For every month-end turn T since July 2021 (when the Standing Repo Facility began):
  - trade date s = two business days before T; the loan runs 7 calendar days
    (to s + 7, rolled to the next business day), so it always spans the turn;
  - the forecast is made at the close of the business day before s, with the
    same quantile model as the main forecast (median only), refit using only
    targets realized before that origin. Nothing after the origin is used;
  - fair term rate = ACT/360 compounding of the model's median TGCR path over the
    loan's fixings; the hypothetical lend is done at fair + X bp;
  - the alternative is rolling the cash overnight at the realized TGCR;
  - edge = term rate - realized compounded overnight rate (bp, ACT/360), and
    $ per $1bn = edge / 10,000 * days / 360 * 1e9.

Everything is measured as a spread to IORB (the term rate is quoted as IORB +
spread, and the realized roll uses each day's TGCR - IORB), so an FOMC move inside
a window does not count as model edge. Windows containing an IORB change are flagged.

Caveat: there are no historical term GC quotes in public data, so we cannot know
whether a lend at fair + X would have been filled. A higher X wins more often on
paper but is less likely to trade. A no-model benchmark (last known TGCR-IORB + X)
shows what the model adds.
"""
import numpy as np
import pandas as pd

from src.forecast import features, models
from src.turns.act360 import accrual_days, compounded_rate

XS = [0, 3, 6, 10]


def _compound_spread(spreads_bp, days):
    """Compounded rate over the window, as bp over a zero base (spread space).

    Compounding at spread level ignores the cross term with IORB, which is
    second order for one week (under 0.01bp).
    """
    return compounded_rate(np.asarray(spreads_bp) / 100.0, days) * 100.0


def run(panel, weekly, start="2021-07-01"):
    from src.forecast.pipeline import full_calendar, weekly_for_features
    p = panel[panel["sofr_rate"].notna()].copy()
    cal = full_calendar(p)
    bd = cal.index
    st = features.origin_state(p, cal, weekly_for_features(weekly))
    turns = cal.index[(cal["month_end"] == 1) & (cal.index >= start) & (cal.index <= p.index[-1])]
    trades = []
    for T in turns:
        tpos = bd.get_loc(T)
        s = bd[tpos - 2]
        end = s + pd.Timedelta(days=7)
        end = bd[bd.searchsorted(end)]
        fix = bd[(bd >= s) & (bd < end)]
        o = bd[bd.get_loc(s) - 1]
        if fix[-1] > p.index[-1]:
            continue
        trades.append((T, s, end, fix, o))

    # One design table: origins every 5th business day (training) plus the trade origins.
    base_origins = p.index[p.index >= "2018-06-01"][::5]
    origins = base_origins.union(pd.DatetimeIndex([t[4] for t in trades]))
    design = models.prepare(features.make_design(st, cal, p, origins, horizons=list(range(1, 61))), "tgcr_iorb")
    design = design.dropna(subset=["last_y"])

    rows = []
    for T, s, end, fix, o in trades:
        train = design[(design["target"] < o) & design["y"].notna() & design["origin"].isin(base_origins)]
        model = models.QuantileLinear(quantiles=[0.5]).fit(train)
        test = design[(design["origin"] == o) & design["target"].isin(fix)].set_index("target").reindex(fix)
        fair_path = model.predict(test.reset_index())[0.5].values
        days = accrual_days(fix, end)
        realized = p["tgcr_iorb"].reindex(fix).values
        fair = _compound_spread(fair_path, days)
        real = _compound_spread(realized, days)
        naive = p["tgcr_iorb"].reindex(bd[bd < o]).dropna().iloc[-1]  # last fixing published by the origin's close
        iorb_change = p["iorb"].reindex(fix).nunique() > 1
        row = {"turn": T.date(), "turn_type": cal.loc[T, "turn_type"], "start": s.date(), "end": end.date(),
               "days": int(days.sum()), "fair_bp": fair, "naive_bp": naive, "realized_roll_bp": real,
               "turn_fix_bp": p.loc[T, "tgcr_iorb"], "iorb_changed": iorb_change}
        for x in XS:
            row[f"edge_model_x{x}"] = fair + x - real
            row[f"edge_naive_x{x}"] = naive + x - real
        rows.append(row)
    return pd.DataFrame(rows)


def summarize(trades):
    out = []
    groups = [("all turns", trades), ("quarter/year-ends", trades[trades["turn_type"] != "month_end"]),
              ("year-ends", trades[trades["turn_type"] == "year_end"])]
    for name, g in groups:
        for rule in ("model", "naive"):
            for x in XS:
                e = g[f"edge_{rule}_x{x}"]
                usd = e / 1e4 * g["days"] / 360 * 1e9
                out.append({"sample": name, "rule": rule, "X_bp": x, "n": len(g),
                            "hit_rate": float((e > 0).mean()), "avg_edge_bp": float(e.mean()),
                            "median_edge_bp": float(e.median()), "worst_edge_bp": float(e.min()),
                            "avg_usd_per_1bn": float(usd.mean()), "worst_usd_per_1bn": float(usd.min())})
    return pd.DataFrame(out)
