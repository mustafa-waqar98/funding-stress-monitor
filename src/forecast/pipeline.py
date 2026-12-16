"""Glue: build features, run the out-of-sample backtest, and make the live forecast."""
import numpy as np
import pandas as pd

from src.calendar.business_days import business_days
from src.calendar.events import calendar_features
from src.config import OUTPUTS
from src.forecast import backtest, features, models


def full_calendar(panel, n_future=80):
    """Historical business days (actual SOFR days) plus rule-based future days."""
    hist = panel.index[panel["sofr_rate"].notna()]
    fut = business_days(hist[-1] + pd.Timedelta(days=1), hist[-1] + pd.Timedelta(days=int(n_future * 1.6) + 40))
    cal_days = hist.append(fut)
    cal = calendar_features(cal_days)
    return cal


def weekly_for_features(weekly):
    """H.4.1 reserves (week average) and H.8 bank assets with their release dates."""
    w = pd.DataFrame(index=weekly.index)
    w["reserves_bn"] = weekly["reserves_wkavg_bn"]
    w["release_date"] = weekly["release_date"]
    w["bank_assets_bn"] = weekly["bank_assets_bn"]
    w["bank_assets_release_date"] = weekly["bank_assets_release_date"]
    return w


def build_design(panel, weekly, origins=None, step=1, extra=None):
    """Design table for all (origin, h) pairs. Origins default to every `step`-th SOFR day."""
    p = panel[panel["sofr_rate"].notna()].copy()
    cal = full_calendar(p)
    st = features.origin_state(p, cal, weekly_for_features(weekly))
    if origins is None:
        origins = p.index[p.index >= "2018-06-01"][::step]
    design = features.make_design(st, cal, p, origins, extra_target_feats=extra)
    return design, cal, p


def run_backtests(panel, weekly, start="2022-01-01", step=3, targets=None, use_gbm=True):
    """Backtest every target. Returns the stacked predictions and a score table."""
    targets = targets or features.TARGETS
    design, cal, p = build_design(panel, weekly, step=step)
    preds = []
    for tgt in targets:
        res = backtest.run_backtest(design, p, cal, tgt, start=start, use_gbm=use_gbm)
        preds.append(res)
    preds = pd.concat(preds, ignore_index=True)
    return preds


def score_table(preds):
    preds = preds.copy()
    preds["h_bucket"] = backtest.horizon_bucket(preds["h"]).astype(str)
    preds["is_turn"] = np.where(preds["turn"] == "none", "non-turn", "turn")
    overall = backtest.score(preds, by=("target_name", "model"))
    by_h = backtest.score(preds, by=("target_name", "model", "h_bucket"))
    by_turn = backtest.score(preds, by=("target_name", "model", "is_turn"))
    return overall, by_h, by_turn


def live_forecast(panel, weekly, model_choice=None, train_end=None, extra=None, train_start="2018-06-01"):
    """Fit on all realized data and forecast h = 1..60 from the latest origin.

    The latest origin is the last business day whose fixing is NOT yet published:
    with SOFR published through t-1, the origin is t.
    """
    p = panel[panel["sofr_rate"].notna()].copy()
    cal = full_calendar(p)
    last_fix = p.index[-1]
    origin = cal.index[cal.index.get_loc(last_fix) + 1]
    # Extend the panel with the origin row (its fixings are unknown, NaN), carrying
    # same-day-known facility data if present in the raw panel.
    ext = p.reindex(p.index.append(pd.DatetimeIndex([origin])))
    for col in ("rrp_bn", "srf_bn"):
        if origin in panel.index and col in panel:
            ext.loc[origin, col] = panel.loc[origin, col]
    ext[["rrp_bn", "srf_bn"]] = ext[["rrp_bn", "srf_bn"]].ffill()
    st = features.origin_state(ext, cal, weekly_for_features(weekly))
    origins_hist = p.index[p.index >= pd.Timestamp(train_start)][::2]  # every 2nd origin: plenty of rows, half the fit time
    design_hist = features.make_design(st, cal, ext, origins_hist, extra_target_feats=extra)
    design_live = features.make_design(st, cal, ext, [origin], extra_target_feats=extra)
    out = []
    for tgt in features.TARGETS:
        train = models.prepare(design_hist, tgt)
        train = train[train["y"].notna() & train["last_y"].notna()]
        live = models.prepare(design_live, tgt)
        choice = (model_choice or {}).get(tgt, "qr")
        cls = models.QuantileGBM if choice == "gbm" else models.QuantileLinear
        model = models.fit_calibrated(cls, train)
        q = model.predict(live)
        q.columns = [f"q{int(round(c * 100)):02d}" for c in q.columns]
        q["target"] = live["target"].values
        q["h"] = live["h"].values
        q["target_name"] = tgt
        q["model"] = choice
        q["origin"] = origin
        q["turn"] = cal["turn_type"].reindex(live["target"]).values
        out.append(q)
    return pd.concat(out, ignore_index=True), origin
