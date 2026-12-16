"""Out-of-sample backtest with an expanding window and quarterly refits.

For each refit date R (first business day of each quarter from `start`):
  - train on every (origin, horizon) row whose TARGET date is before R, so all
    training outcomes were published before the first forecast made at R;
  - forecast every test origin in [R, next refit) for h = 1..60.
Outcomes are compared with the realized fixings. Nothing realized after an
origin is used to build that origin's features (see features.py).
"""
import numpy as np
import pandas as pd

from src.forecast import models


def run_backtest(design, panel, calendar, target, start="2022-01-01", end=None,
                 use_gbm=True, refit_freq="QS", gbm_refit_freq="YS"):
    d = models.prepare(design, target)
    d = d.dropna(subset=["last_y"])
    if end is None:
        end = d["origin"].max()
    test_mask = (d["origin"] >= pd.Timestamp(start)) & (d["origin"] <= pd.Timestamp(end)) & d["y"].notna()
    refits = pd.date_range(start, end, freq=refit_freq)
    if len(refits) == 0 or refits[0] > pd.Timestamp(start):
        refits = refits.insert(0, pd.Timestamp(start))
    panel_y = panel[target]
    out = []
    gbm = None
    for i, R in enumerate(refits):
        nxt = refits[i + 1] if i + 1 < len(refits) else pd.Timestamp(end) + pd.Timedelta(days=1)
        train = d[(d["target"] < R) & d["y"].notna()]
        test = d[test_mask & (d["origin"] >= R) & (d["origin"] < nxt)]
        if test.empty or len(train) < 500:
            continue
        lin = models.QuantileLinear().fit(train)
        preds = {"qr_raw": lin.predict(test)}
        preds["qr"] = models.fit_calibrated(models.QuantileLinear, train).predict(test)
        if use_gbm:
            # GBM is slow: refit once a year, reuse within the year (still no look-ahead).
            if i == 0 or R.year != refits[i - 1].year or gbm is None:
                gbm = models.fit_calibrated(models.QuantileGBM, train)
            preds["gbm"] = gbm.predict(test)
        for kind in ("last_value", "same_day_last_mo", "last_turn"):
            p_train = models.benchmark_point(train, panel_y, kind, calendar)
            p_test = models.benchmark_point(test, panel_y, kind, calendar)
            band = models.empirical_band(p_train, train["y"], train["h"], p_test, test["h"])
            band.index = test.index
            preds[kind] = band
        for name, q in preds.items():
            block = q.copy()
            block.columns = [f"q{int(round(c * 100)):02d}" for c in block.columns]
            block["model"] = name
            block["origin"] = test["origin"].values
            block["target"] = test["target"].values
            block["h"] = test["h"].values
            block["y"] = test["y"].values
            block["turn"] = calendar["turn_type"].reindex(test["target"]).values
            out.append(block)
    res = pd.concat(out, ignore_index=True)
    res["target_name"] = target
    return res


def score(res, by=("model",)):
    """Pinball loss (average over quantiles and per quantile) and tail coverage."""
    qcols = [c for c in res.columns if c.startswith("q") and c[1:].isdigit()]
    qs = [int(c[1:]) / 100 for c in qcols]
    rows = []
    for key, g in res.groupby(list(by)):
        y = g["y"].values
        row = dict(zip(by, key if isinstance(key, tuple) else (key,)))
        losses = []
        for c, q in zip(qcols, qs):
            e = y - g[c].values
            losses.append(np.mean(np.maximum(q * e, (q - 1) * e)))
            row[f"pin_{c}"] = losses[-1]
        row["pinball_avg"] = float(np.mean(losses))
        row["mae_median"] = float(np.mean(np.abs(y - g["q50"].values)))
        row["cov_below_q01"] = float(np.mean(y < g["q01"].values))
        row["cov_above_q99"] = float(np.mean(y > g["q99"].values))
        row["cov_below_q05"] = float(np.mean(y < g["q05"].values))
        row["cov_above_q95"] = float(np.mean(y > g["q95"].values))
        row["n"] = len(g)
        rows.append(row)
    return pd.DataFrame(rows)


def horizon_bucket(h):
    return pd.cut(h, [0, 5, 20, 40, 60], labels=["1-5", "6-20", "21-40", "41-60"])
