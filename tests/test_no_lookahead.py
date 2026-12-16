"""No look-ahead: features and benchmarks for an origin must not change when
anything published after that origin is changed.

The test scrambles every value that is NOT yet published at the close of the
origin day (fixings from the origin onward, the TGA from the origin onward, ON RRP
and SRF after the origin, H.4.1 weeks released after the origin) and checks the
origin's features are identical.
"""
import numpy as np
import pandas as pd
import pytest

from src.calendar.events import calendar_features
from src.forecast import features, models

ORIGINS = ["2019-09-13", "2022-12-28", "2025-10-29", "2026-06-29"]


def _synthetic_panel():
    """A synthetic panel so the test runs without downloads (and on CI)."""
    rng = np.random.default_rng(0)
    from src.calendar.business_days import business_days
    bd = business_days("2018-04-02", "2026-12-14")
    n = len(bd)
    p = pd.DataFrame(index=bd)
    p.index.name = "date"
    for col in features.TARGETS:
        p[col] = rng.normal(0, 5, n).cumsum() * 0.05 + rng.normal(0, 3, n)
    p["rrp_bn"] = np.abs(rng.normal(500, 300, n))
    p["srf_bn"] = np.abs(rng.normal(0, 5, n))
    p["tga_bn"] = 800 + rng.normal(0, 50, n)
    wed = bd[bd.dayofweek == 2]
    weekly = pd.DataFrame({"reserves_bn": 3000 + rng.normal(0, 100, len(wed)),
                           "bank_assets_bn": 22000 + rng.normal(0, 100, len(wed))}, index=wed)
    weekly["release_date"] = weekly.index + pd.Timedelta(days=1)
    weekly["bank_assets_release_date"] = weekly.index + pd.Timedelta(days=9)
    weekly.index.name = "date"
    return p, weekly


def _scramble_after(panel, weekly, origin, seed):
    rng = np.random.default_rng(seed)
    p = panel.copy()
    w = weekly.copy()
    o = pd.Timestamp(origin)
    fix = p.index >= o           # fixings for the origin day are published the next morning
    for col in features.TARGETS:
        p.loc[fix, col] = rng.normal(100, 50, fix.sum())
    p.loc[p.index >= o, "tga_bn"] = rng.normal(0, 999, (p.index >= o).sum())  # DTS for t comes on t+1
    after = p.index > o          # ON RRP / SRF results are same-day
    p.loc[after, "rrp_bn"] = rng.uniform(0, 3000, after.sum())
    p.loc[after, "srf_bn"] = rng.uniform(0, 500, after.sum())
    late = w["release_date"] > o
    w.loc[late, "reserves_bn"] = rng.normal(0, 9999, late.sum())
    late_ba = w["bank_assets_release_date"] > o
    w.loc[late_ba, "bank_assets_bn"] = rng.normal(1, 9999, late_ba.sum())
    return p, w


@pytest.mark.parametrize("origin", ORIGINS)
def test_origin_state_ignores_future(origin):
    panel, weekly = _synthetic_panel()
    cal = calendar_features(panel.index)
    base = features.origin_state(panel, cal, weekly).loc[origin]
    p2, w2 = _scramble_after(panel, weekly, origin, seed=1)
    scrambled = features.origin_state(p2, cal, w2).loc[origin]
    pd.testing.assert_series_equal(base, scrambled, check_names=False)


@pytest.mark.parametrize("kind", ["last_value", "same_day_last_mo", "last_turn"])
def test_benchmarks_ignore_future(kind):
    panel, weekly = _synthetic_panel()
    cal = calendar_features(panel.index)
    origin = "2025-10-29"
    state = features.origin_state(panel, cal, weekly)
    design = features.make_design(state, cal, panel, [pd.Timestamp(origin)])
    d = models.prepare(design, "sofr_iorb")
    base = models.benchmark_point(d, panel["sofr_iorb"], kind, cal)
    p2, w2 = _scramble_after(panel, weekly, origin, seed=2)
    state2 = features.origin_state(p2, cal, w2)
    d2 = models.prepare(features.make_design(state2, cal, p2, [pd.Timestamp(origin)]), "sofr_iorb")
    scrambled = models.benchmark_point(d2, p2["sofr_iorb"], kind, cal)
    np.testing.assert_allclose(base.values, scrambled.values)
    # and the feature columns are identical too (targets obviously differ)
    feat_cols = [c for c in models.LINEAR_FEATURES if c in d]
    pd.testing.assert_frame_equal(d[feat_cols], d2[feat_cols])
