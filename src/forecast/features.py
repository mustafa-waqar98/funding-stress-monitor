"""Features for the SOFR-IORB forecast, built with publication lags (no look-ahead).

A forecast is made at the close of business day t (the "origin") for a target
business day T = t + h, h = 1..60. What is known at the close of t (DECISIONS.md D6):
  - SOFR / TGCR / BGCR / EFFR fixings up to t-1 (day t is published on t+1)
  - ON RRP and SRF take-up up to t (results are published the same day)
  - the TGA from the Daily Treasury Statement up to t-1
  - H.4.1 reserves for the latest Wednesday released (Thursday 4:30pm) on or before t
  - H.8 bank assets released on or before t
  - the whole calendar of T (turns, tax dates, MBS dates): known years ahead

Every state variable below is built so that the row for origin t only uses
those inputs. tests/test_no_lookahead.py checks this by truncating the data.
"""
import numpy as np
import pandas as pd

# Targets in basis points, all relative to IORB on the target date.
TARGETS = ["sofr_iorb", "tgcr_iorb", "sofr_p99_iorb", "sofr_p1_iorb"]

# Calendar flags of the target date used by the models.
CAL_COLS = ["month_end", "quarter_end", "year_end", "pre_me_1", "post_me_1",
            "mid_month", "corp_tax", "indiv_tax", "mbs_pay_25", "gse_window"]

HORIZONS = list(range(1, 61))


def turn_premia(spread, calendar):
    """Premium on each month-end: spread on the turn minus a pre-turn baseline.

    Baseline = median spread over business days T-12..T-3 (skipping the two days
    just before the turn, which are often already elevated). Returns a Series
    indexed by turn date with columns premium and turn_type.
    """
    spread = spread.dropna()
    idx = spread.index
    rows = []
    turns = calendar.index[(calendar["month_end"] == 1) & calendar.index.isin(idx)]
    for T in turns:
        pos = idx.get_loc(T)
        if pos < 12:
            continue
        base = spread.iloc[pos - 12: pos - 2].median()
        rows.append((T, spread.loc[T] - base, base, calendar.loc[T, "turn_type"]))
    return pd.DataFrame(rows, columns=["date", "premium", "baseline", "turn_type"]).set_index("date")


def _asof_join(origins, frame, release_col, value_cols):
    """Attach to each origin the latest row of `frame` whose release date <= origin."""
    left = pd.DataFrame({"origin": origins})
    right = frame[[release_col] + value_cols].dropna(subset=[release_col]).sort_values(release_col)
    out = pd.merge_asof(left.sort_values("origin"), right, left_on="origin",
                        right_on=release_col, direction="backward")
    return out.set_index("origin")[value_cols]


def origin_state(panel, calendar, weekly=None):
    """State variables known at the close of each business day in `panel`.

    panel: daily DataFrame indexed by business day with at least the spread
           columns in TARGETS (bp), rrp_bn, srf_bn, tga_bn.
    calendar: calendar features (src.calendar.events) covering the panel.
    weekly: H.4.1 frame with columns reserves_bn, release_date and optionally
            bank_assets_bn, bank_assets_release_date.
    """
    st = pd.DataFrame(index=panel.index)
    st.index.name = "origin"

    # Fixings: the last one known at the close of t is t-1.
    for col in TARGETS:
        st[f"last_{col}"] = panel[col].shift(1)

    # Typical level away from turns: median of the last 10 known non-turn fixings.
    non_turn = panel["sofr_iorb"].where(calendar.reindex(panel.index)["month_end"] == 0)
    st["base_sofr_iorb"] = non_turn.shift(1).rolling(10, min_periods=5).median()
    st["base_p99_iorb"] = panel["sofr_p99_iorb"].where(
        calendar.reindex(panel.index)["month_end"] == 0).shift(1).rolling(10, min_periods=5).median()
    st["base_tgcr_iorb"] = panel["tgcr_iorb"].where(
        calendar.reindex(panel.index)["month_end"] == 0).shift(1).rolling(10, min_periods=5).median()

    # Last known month-end and quarter-end premia (known the day after the turn
    # is published, i.e. from turn date + 2 business days at the close).
    prem = turn_premia(panel["sofr_iorb"], calendar)
    prem99 = turn_premia(panel["sofr_p99_iorb"], calendar)
    bd = panel.index
    known_from = pd.Series(bd, index=bd).shift(-1)  # fixing T is known at close of T+1
    prem["known"] = known_from.reindex(prem.index).values
    prem99["known"] = known_from.reindex(prem99.index).values
    st["last_me_prem"] = _asof_join(bd, prem.reset_index(), "known", ["premium"])["premium"].values
    qe = prem[prem["turn_type"].isin(["quarter_end", "year_end"])].reset_index()
    st["last_qe_prem"] = _asof_join(bd, qe, "known", ["premium"])["premium"].values
    st["last_me_prem99"] = _asof_join(bd, prem99.reset_index(), "known", ["premium"])["premium"].values
    qe99 = prem99[prem99["turn_type"].isin(["quarter_end", "year_end"])].reset_index()
    st["last_qe_prem99"] = _asof_join(bd, qe99, "known", ["premium"])["premium"].values

    # Facility usage, same-day known. Log scale: what matters is near zero vs large.
    st["rrp_bn"] = panel["rrp_bn"]
    st["log_rrp"] = np.log1p(panel["rrp_bn"].clip(lower=0))
    st["srf_bn"] = panel["srf_bn"]
    st["srf_5d_max"] = panel["srf_bn"].rolling(5, min_periods=1).max()

    # TGA up to t-1.
    st["tga_bn"] = panel["tga_bn"].shift(1)

    # Reserves from the H.4.1 as released.
    if weekly is not None:
        res = _asof_join(bd, weekly.reset_index(), "release_date", ["reserves_bn"])
        st["reserves_bn"] = res["reserves_bn"].values
        if "bank_assets_bn" in weekly:
            ba = weekly[["bank_assets_bn", "bank_assets_release_date"]].dropna()
            ba = _asof_join(bd, ba.reset_index(), "bank_assets_release_date", ["bank_assets_bn"])
            st["reserves_ratio"] = 100 * st["reserves_bn"] / ba["bank_assets_bn"].values
    return st


def make_design(state, calendar, panel, origins, horizons=HORIZONS, extra_target_feats=None):
    """Stack (origin, horizon) pairs into one modelling table.

    Each row: state at origin t, calendar flags of target T = t + h, the horizon,
    and the realized targets on T (NaN if T is in the future).
    extra_target_feats: optional DataFrame indexed by (origin, target) with
    target-date features that depend on the origin (e.g. projected reserves).
    """
    bd = calendar.index  # must extend past the panel for live forecasts
    pos = bd.get_indexer(origins)
    if (pos < 0).any():
        raise ValueError("origins must be business days in the calendar")
    rows = []
    for h in horizons:
        tpos = pos + h
        ok = tpos < len(bd)
        part = pd.DataFrame({"origin": np.asarray(origins)[ok], "target": bd[tpos[ok]], "h": h})
        rows.append(part)
    d = pd.concat(rows, ignore_index=True)
    d = d.join(state, on="origin")
    cal = calendar[CAL_COLS + ["dow", "bdays_to_me"]].add_prefix("T_")
    d = d.join(cal, on="target")
    for col in TARGETS:
        d[col] = panel[col].reindex(d["target"]).values
    d["iorb_T_known"] = np.nan  # placeholder; policy-rate path is not modelled
    if extra_target_feats is not None:
        d = d.join(extra_target_feats, on=["origin", "target"])
    # Interactions: a turn on T scaled by the last comparable turn premium.
    d["me_x_lastprem"] = d["T_month_end"] * d["last_me_prem"]
    d["qe_x_lastprem"] = d["T_quarter_end"] * d["last_qe_prem"]
    d["me_x_lastprem99"] = d["T_month_end"] * d["last_me_prem99"]
    d["qe_x_lastprem99"] = d["T_quarter_end"] * d["last_qe_prem99"]
    d["log_h"] = np.log(d["h"])
    d = d.drop(columns=["iorb_T_known"])
    return d
