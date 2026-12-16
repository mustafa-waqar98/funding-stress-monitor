"""Quantile models for the SOFR-IORB spread and naive benchmarks.

Main model: linear quantile regression (statsmodels QuantReg), one fit per
quantile. Challenger: gradient boosting with a quantile loss (scikit-learn
HistGradientBoostingRegressor). The challenger is used only if it wins out of
sample (see backtest.py and RESULTS.md).

Benchmarks (all with an empirical error band so they can be scored on pinball
loss and tail coverage like the models):
  last_value       - the last published fixing (t-1) carried forward
  same_day_last_mo - the fixing on the same calendar day one month before the
                     target (previous business day if needed), if it is known at
                     the origin; otherwise the last value
  last_turn        - if the target is a month-end, the last comparable turn
                     (year-end -> last quarter-end, quarter-end -> last
                     quarter-end, month-end -> last month-end); otherwise last value
"""
import warnings

import numpy as np
import pandas as pd
import statsmodels.api as sm
from sklearn.ensemble import HistGradientBoostingRegressor

QUANTILES = [0.01, 0.05, 0.25, 0.5, 0.75, 0.95, 0.99]

# Features for the linear model. Turn dummies, interactions with the last turn
# premium, the starting level, horizon and liquidity state.
LINEAR_FEATURES = [
    "last_y", "base_y", "log_h", "base_x_logh",
    "T_month_end", "T_quarter_end", "T_year_end", "T_pre_me_1", "T_post_me_1",
    "T_mid_month", "T_corp_tax", "T_mbs_pay_25", "T_gse_window",
    "me_x_lastprem_y", "qe_x_lastprem_y",
    "log_rrp", "rrp_x_me", "srf_5d_max",
]

GBM_FEATURES = [
    "last_y", "base_y", "h",
    "T_month_end", "T_quarter_end", "T_year_end", "T_pre_me_1", "T_post_me_1",
    "T_mid_month", "T_corp_tax", "T_indiv_tax", "T_mbs_pay_25", "T_gse_window",
    "T_dow", "T_bdays_to_me", "last_me_prem_y", "last_qe_prem_y",
    "log_rrp", "srf_5d_max",
]


def prepare(design, target):
    """Add target-specific columns (last value, baseline, last turn premia)."""
    d = design.copy()
    d["y"] = d[target]
    d["last_y"] = d[f"last_{target}"]
    base_col = {"sofr_iorb": "base_sofr_iorb", "tgcr_iorb": "base_tgcr_iorb",
                "sofr_p99_iorb": "base_p99_iorb"}.get(target)
    d["base_y"] = d[base_col] if base_col else d["last_y"]
    d["base_x_logh"] = d["base_y"] * d["log_h"]
    if target in ("sofr_p99_iorb",):
        d["last_me_prem_y"] = d["last_me_prem99"]
        d["last_qe_prem_y"] = d["last_qe_prem99"]
    else:
        d["last_me_prem_y"] = d["last_me_prem"]
        d["last_qe_prem_y"] = d["last_qe_prem"]
    d["me_x_lastprem_y"] = d["T_month_end"] * d["last_me_prem_y"]
    d["qe_x_lastprem_y"] = d["T_quarter_end"] * d["last_qe_prem_y"]
    # How much ON RRP cushion there is matters most on turns.
    d["rrp_x_me"] = d["T_month_end"] * d["log_rrp"]
    return d


class QuantileLinear:
    """One linear quantile regression per quantile, with monotone rearrangement."""

    def __init__(self, features=LINEAR_FEATURES, quantiles=QUANTILES):
        self.features = features
        self.quantiles = quantiles
        self.params = {}

    def fit(self, d):
        d = d.dropna(subset=self.features + ["y"])
        X = sm.add_constant(d[self.features].astype(float), has_constant="add")
        y = d["y"].astype(float)
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            for q in self.quantiles:
                res = sm.QuantReg(y, X).fit(q=q, max_iter=5000)
                self.params[q] = res.params
        return self

    def predict(self, d):
        X = sm.add_constant(d[self.features].astype(float), has_constant="add")
        out = pd.DataFrame({q: X.values @ self.params[q].values for q in self.quantiles}, index=d.index)
        # Quantile crossing: sort each row so q01 <= q05 <= ... <= q99.
        out[:] = np.sort(out.values, axis=1)
        return out


class QuantileGBM:
    """Gradient boosting with quantile loss, one model per quantile."""

    def __init__(self, features=GBM_FEATURES, quantiles=QUANTILES):
        self.features = features
        self.quantiles = quantiles
        self.models = {}

    def fit(self, d):
        d = d.dropna(subset=["y", "last_y"])
        for q in self.quantiles:
            m = HistGradientBoostingRegressor(loss="quantile", quantile=q, max_iter=300,
                                              learning_rate=0.05, max_leaf_nodes=15,
                                              min_samples_leaf=40, random_state=0)
            m.fit(d[self.features].astype(float), d["y"].astype(float))
            self.models[q] = m
        return self

    def predict(self, d):
        out = pd.DataFrame({q: self.models[q].predict(d[self.features].astype(float))
                            for q in self.quantiles}, index=d.index)
        out[:] = np.sort(out.values, axis=1)
        return out


def benchmark_point(d, panel_y, kind, calendar):
    """Point forecast of a naive benchmark for each row of the design table.

    panel_y: the realized target series (indexed by business day).
    Only values published by the origin (fixing dates <= origin - 1) are used.
    """
    last = d["last_y"].values.copy()
    if kind == "last_value":
        return pd.Series(last, index=d.index)
    known = panel_y.dropna()
    bd = calendar.index
    origin_pos = bd.get_indexer(d["origin"])
    if kind == "same_day_last_mo":
        ref = (d["target"] - pd.DateOffset(months=1)).values
        # previous business day on or before the reference date
        rpos = bd.searchsorted(ref, side="right") - 1
        ok = rpos <= origin_pos - 1  # must already be published at the origin
        vals = known.reindex(bd[np.clip(rpos, 0, len(bd) - 1)]).values
        out = np.where(ok & ~np.isnan(vals), vals, last)
        return pd.Series(out, index=d.index)
    if kind == "last_turn":
        out = last.copy()
        me = calendar.index[calendar["month_end"] == 1]
        qe = calendar.index[calendar["quarter_end"] == 1]
        for i, (o, t) in enumerate(zip(d["origin"], d["target"])):
            if calendar.at[t, "month_end"] != 1:
                continue
            pool = qe if calendar.at[t, "quarter_end"] == 1 else me
            prior = pool[pool < o]  # turn fixing T published at T+1 <= origin
            prior = [p for p in prior if p in known.index]
            if prior:
                out[i] = known.loc[prior[-1]]
        return pd.Series(out, index=d.index)
    raise ValueError(kind)


def empirical_band(point_train, y_train, h_train, point_test, h_test, quantiles=QUANTILES):
    """Turn a point benchmark into quantiles using its training errors by horizon bucket."""
    buckets = np.array([1, 5, 10, 20, 40, 61])
    def bucket(h):
        return np.searchsorted(buckets, np.asarray(h), side="right")
    err = pd.DataFrame({"e": np.asarray(y_train) - np.asarray(point_train), "b": bucket(h_train)}).dropna()
    qtab = err.groupby("b")["e"].quantile(quantiles).unstack()
    allq = err["e"].quantile(quantiles)
    b_test = bucket(h_test)
    rows = [qtab.loc[b].values if b in qtab.index else allq.values for b in b_test]
    return pd.DataFrame(np.asarray(point_test)[:, None] + np.vstack(rows), columns=quantiles)


def pinball(y, qpred, quantiles=QUANTILES):
    """Mean pinball loss per quantile (bp). y: array, qpred: DataFrame with quantile columns."""
    y = np.asarray(y, dtype=float)
    out = {}
    for q in quantiles:
        e = y - qpred[q].values
        out[q] = np.nanmean(np.maximum(q * e, (q - 1) * e))
    return pd.Series(out)


def coverage(y, qpred):
    """Share of outcomes below each predicted quantile (should equal the quantile)."""
    y = np.asarray(y, dtype=float)
    return pd.Series({q: np.nanmean(y < qpred[q].values) for q in qpred.columns})
