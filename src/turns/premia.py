"""History of month-end, quarter-end and year-end premia, by regime.

Premium on a turn = spread printed on the turn date minus the median spread over
business days T-12..T-3 (same definition as features.turn_premia). We also
look at the first business day after the turn (the "day after"), because some
pressure (Treasury coupon settlements on the 1st when month-end is a weekend)
lands there.

Regimes (by the state of reserves and the ON RRP):
  2018-04 to 2020-02  "Scarce-ish 2018-19"  reserves falling to ~8-9% of bank assets,
                                             ON RRP unused; Sept 2019 spike
  2020-03 to 2021-03  "QE ramp"              reserves surging
  2021-04 to 2025-06  "RRP buffer"           ON RRP large (peaked $2.5tn), abundant
  2025-07 to now      "RRP drained"          ON RRP near zero, reserves near the
                                             ample boundary; late-2025 pressure
"""
import numpy as np
import pandas as pd

from src.forecast.features import turn_premia

REGIMES = [
    ("Scarce-ish 2018-19", "2018-04-01", "2020-02-29"),
    ("QE ramp 2020-21", "2020-03-01", "2021-03-31"),
    ("RRP buffer 2021-25", "2021-04-01", "2025-06-30"),
    ("RRP drained 2025-26", "2025-07-01", "2099-12-31"),
]


def regime_of(dates):
    dates = pd.DatetimeIndex(dates)
    out = pd.Series("", index=dates)
    for name, a, b in REGIMES:
        out[(dates >= a) & (dates <= b)] = name
    return out.values


def premia_table(panel, calendar, cols=("sofr_iorb", "sofr_p99_iorb", "tgcr_iorb")):
    """One row per month-end with premia for each spread and the regime."""
    frames = []
    for col in cols:
        p = turn_premia(panel[col], calendar)
        p = p.rename(columns={"premium": f"prem_{col}", "baseline": f"base_{col}"})
        frames.append(p if not frames else p.drop(columns=["turn_type"]))
    out = pd.concat(frames, axis=1)
    out["level_sofr_iorb"] = panel["sofr_iorb"].reindex(out.index)
    out["level_sofr_p99_iorb"] = panel["sofr_p99_iorb"].reindex(out.index)
    out["regime"] = regime_of(out.index)
    return out


def regime_summary(table, col="prem_sofr_iorb"):
    g = table.groupby(["regime", "turn_type"])[col]
    s = g.agg(["count", "median", "mean", "max"]).round(1)
    order = {name: i for i, (name, _, _) in enumerate(REGIMES)}
    s = s.reset_index()
    s["o"] = s["regime"].map(order)
    return s.sort_values(["o", "turn_type"]).drop(columns="o")
