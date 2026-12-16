"""Run the whole pipeline: data -> calendar -> balance sheet -> demand curve ->
backtest -> live forecast -> year-end -> dashboard.

Usage (from the repo root):
    python3 run_all.py                  # use cached downloads where present
    python3 run_all.py --refresh        # re-download everything
    python3 run_all.py --skip-backtest  # reuse outputs/backtest_*.csv (faster)

Outputs go to outputs/ (CSV tables, summary.json, dashboard.html).
"""
import argparse
import json
import time

import numpy as np
import pandas as pd

from src.balance_sheet import identity, projection, validate
from src.calendar.settlement import net_settlement
from src.config import OUTPUTS
from src.data import nyfed, treasury
from src.data.build import build_daily
from src.demand_curve import curve
from src.forecast import pipeline
from src.turns import act360, premia

RMP_SCENARIOS = {"rmp_0": 0.0, "rmp_10": 10.0, "rmp_40": 40.0}
HORIZON = 60


def log(msg, t0=[time.time()]):
    print(f"[{time.time() - t0[0]:6.0f}s] {msg}", flush=True)


SRF_START = "2021-07-29"   # the Standing Repo Facility starts; IORB replaces IOER
TAIL_COLS = ["q01", "q05", "q95", "q99"]


def combine_centre_tails(fc_full, fc_srf):
    """Centre (25th-75th) from the full-sample model, tails from the SRF-era model.

    The full-sample model learns year-end tails from Dec 2018 (+385bp at the 99th
    percentile of volume), before the Fed had a standing repo backstop; it put the
    95th percentile of the Dec 31 2026 p99 print at +379bp. Since the SRF (July
    2021) the highest p99 print has been +55bp. Tails are therefore estimated on
    the SRF era only; the centre keeps the longer sample (the medians of the two
    models differ by under 2bp at year-end).
    """
    key = ["target_name", "target"]
    out = fc_full.copy()
    srf = fc_srf.set_index(key)[TAIL_COLS]
    out = out.set_index(key)
    out.loc[srf.index.intersection(out.index), TAIL_COLS] = srf
    qcols = ["q01", "q05", "q25", "q50", "q75", "q95", "q99"]
    out[qcols] = np.sort(out[qcols].values, axis=1)
    return out.reset_index()


def liquidity_projection(panel, weekly, cal):
    """Settlement calendar, TGA path and reserves paths for the next 60 business days."""
    p = panel[panel["sofr_rate"].notna()]
    last_tga_day = panel["tga_bn"].dropna().index[-1]
    bd = cal.index
    start_pos = bd.get_loc(last_tga_day) + 1
    dates = bd[start_pos: start_pos + HORIZON + 5]
    auctions = treasury.fetch_auctions()
    mspd = treasury.fetch_mspd()
    soma = nyfed.fetch_soma_treasury_holdings()
    ns = net_settlement(auctions, soma, last_tga_day, dates[-1], cal, mspd)
    model = projection.fit_primary_model(panel["primary_flow_bn"].dropna(), cal, end=dates[0])
    prim = projection.predict_primary(model, cal, dates)
    tga0 = panel.loc[last_tga_day, "tga_bn"]
    tga_path, bill_adj = projection.project_tga_financed(tga0, dates, ns, prim)

    res0 = panel.loc[last_tga_day, "reserves_est_bn"]
    rrp0 = panel.loc[last_tga_day, "rrp_bn"]
    w = weekly["fed_notes_wed_bn"].dropna()
    cur_growth = (w.iloc[-1] - w.iloc[-53]) / 252 if len(w) > 53 else 0.0
    out = pd.DataFrame(index=dates)
    out.index.name = "date"
    out = out.join(ns[["bills_issue", "coupon_issue", "bills_mat", "coupon_mat", "net", "net_cash", "projected_share"]])
    out["bill_financing_adj"] = bill_adj
    out["net_debt_total"] = out["net_cash"] + out["bill_financing_adj"]
    out["primary_flow"] = prim
    out["tga"] = tga_path
    for name, rmp in RMP_SCENARIOS.items():
        out[f"reserves_{name}"] = projection.project_reserves(res0, tga0, tga_path, rrp_now=rrp0,
                                                              rmp_per_month=rmp,
                                                              currency_growth_per_day=cur_growth)
    meta = {"last_tga_day": str(last_tga_day.date()), "tga0": float(tga0), "reserves0": float(res0),
            "rrp0": float(rrp0), "currency_growth_per_day": float(cur_growth),
            "announced_until": str(pd.Timestamp(ns.attrs["announced_until"]).date())}
    return out, meta


def demand_curve_analysis(panel, weekly, liq):
    f = curve.weekly_frame(panel, weekly)
    fits = {}
    for y in ("effr_iorb", "sofr_iorb", "tgcr_rrp"):
        for shift in (False, True):
            fits[f"{y}{'_shift' if shift else ''}"] = curve.fit_curve(f, y, allow_shift=shift)
    main = fits["effr_iorb"]
    t_now = f["t"].iloc[-1]
    ba_now = weekly["bank_assets_bn"].dropna().iloc[-1]
    res_now = weekly["reserves_wkavg_bn"].dropna().iloc[-1]
    summaries = {}
    for key, fit in fits.items():
        s = curve.summarize(f, fit, res_now, ba_now, t_now, projected_bn=liq["reserves_rmp_10"].values)
        s.update({k: (float(v) if isinstance(v, (float, np.floating)) else v)
                  for k, v in fit.items() if k in ("a", "b", "c", "shift", "rmse", "r2", "n")})
        for thr in (-0.5, -2.0):
            s[f"x_steep_{thr}"] = float(curve.steep_point(fit, t_now, thr))
        summaries[key] = s
    rolling = curve.rolling_slope(f, "effr_iorb")
    rde = nyfed_rde()
    return f, fits, summaries, rolling, rde, {"t_now": t_now, "bank_assets_now": ba_now, "reserves_now": res_now}


def nyfed_rde():
    from src.data import fred
    try:
        return fred.fetch_nyfed_rde()
    except Exception as exc:  # the comparison is optional
        print("NY Fed RDE unavailable:", exc)
        return None


def year_end_table(fc, cal):
    """The forecast around the turn: last week of December and first week of January."""
    s = fc[fc["target_name"] == "sofr_iorb"].set_index("target")
    p99 = fc[fc["target_name"] == "sofr_p99_iorb"].set_index("target")
    tg = fc[fc["target_name"] == "tgcr_iorb"].set_index("target")
    win = s.loc["2026-12-21":"2027-01-08"]
    out = pd.DataFrame({
        "sofr_iorb_q05": win["q05"], "sofr_iorb_q25": win["q25"], "sofr_iorb_q50": win["q50"],
        "sofr_iorb_q75": win["q75"], "sofr_iorb_q95": win["q95"], "sofr_iorb_q99": win["q99"],
        "tgcr_iorb_q50": tg["q50"].reindex(win.index),
        "sofr_p99_iorb_q50": p99["q50"].reindex(win.index),
        "sofr_p99_iorb_q95": p99["q95"].reindex(win.index),
    })
    out.index.name = "date"
    return out


def futures_implications(fc, panel, cal, iorb_now):
    """Turn contribution to SR1 Dec/Jan and SR3 Z6 using the median forecast path.

    Assumes IORB stays at its current level through the window (next FOMC is
    late January 2027). Realized SOFR is used for days already published.
    """
    s = fc[fc["target_name"] == "sofr_iorb"].set_index("target")
    path = panel["sofr_rate"].dropna().copy()
    fut = iorb_now + s["q50"] / 100.0
    path = pd.concat([path, fut[~fut.index.isin(path.index)]]).sort_index()
    # Fill business days with no fixing and no forecast: today's unpublished fixing
    # and days past the 60-day horizon get the median forecast on non-turn days.
    non_turn = s.loc[(s["turn"] == "none").values, "q50"]
    flat_level = iorb_now + non_turn.tail(10).median() / 100.0
    bd_all = cal.index[(cal.index >= path.index.min())]
    path = path.reindex(bd_all)
    path = path.fillna(flat_level)
    # A no-turn counterfactual: replace each forecast month-end with the median of
    # the forecast on the five business days before it.
    flat = path.copy()
    for d in s.index[(s["turn"] != "none").values]:
        pos = path.index.get_loc(d)
        flat.loc[d] = path.iloc[pos - 5: pos].median()
    bd = cal.index
    res = {}
    for name, fn, args in (("SR1 Dec-26", act360.sr1_fair_value, (2026, 12)),
                           ("SR1 Jan-27", act360.sr1_fair_value, (2027, 1)),
                           ("SR3 Dec-26 (Z6)", act360.sr3_fair_value, (2026, 12))):
        try:
            with_turn = fn(path, *args, bd)
            no_turn = fn(flat, *args, bd)
            res[name] = {"fair_price": round(with_turn, 4), "turn_cost_bp": round((no_turn - with_turn) * 100, 2)}
        except ValueError as exc:
            res[name] = {"error": str(exc)}
    start, end = act360.sr3_reference_period(2026, 12)
    res["year_end_weight_in_SR3_Z6"] = act360.turn_weight("2026-12-31", start, end, bd)
    res["year_end_weight_in_SR1_Dec"] = act360.turn_weight("2026-12-31", *act360.sr1_reference_period(2026, 12), bd)
    return res


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--refresh", action="store_true")
    ap.add_argument("--skip-backtest", action="store_true")
    ap.add_argument("--with-gbm", action="store_true", help="also backtest the GBM challenger (slow)")
    args = ap.parse_args()

    log("building daily panel")
    panel, weekly = build_daily(refresh=args.refresh)
    p = panel[panel["sofr_rate"].notna()]
    cal = pipeline.full_calendar(p, n_future=90)
    cal.to_csv(OUTPUTS / "calendar.csv")

    log("liquidity projection (settlement, TGA, reserves)")
    liq, liq_meta = liquidity_projection(panel, weekly, cal)
    liq.to_csv(OUTPUTS / "liquidity_projection.csv")
    decomp = identity.decompose(weekly)
    decomp.to_csv(OUTPUTS / "balance_sheet_decomposition.csv")

    log("TGA projection out-of-sample validation")
    tga_paths = validate.tga_backtest(panel, cal, treasury.fetch_auctions(), treasury.fetch_mspd())
    tga_scores = validate.tga_scores(tga_paths)
    tga_paths.to_csv(OUTPUTS / "tga_backtest_paths.csv", index=False)
    tga_scores.to_csv(OUTPUTS / "tga_backtest_scores.csv", index=False)

    log("reserve demand curve")
    frame, fits, dc_summary, rolling, rde, dc_meta = demand_curve_analysis(panel, weekly, liq)
    frame.to_csv(OUTPUTS / "demand_curve_weekly.csv")
    rolling.to_csv(OUTPUTS / "demand_curve_rolling_slope.csv")

    if args.skip_backtest and (OUTPUTS / "backtest_predictions.parquet").exists():
        log("reusing backtest predictions")
        preds = pd.read_parquet(OUTPUTS / "backtest_predictions.parquet")
    else:
        log("backtest (QR vs naive benchmarks), 3 targets")
        preds = pipeline.run_backtests(panel, weekly, step=5,
                                       targets=["sofr_iorb", "tgcr_iorb", "sofr_p99_iorb"],
                                       use_gbm=args.with_gbm)
        preds.to_parquet(OUTPUTS / "backtest_predictions.parquet")
    overall, by_h, by_turn = pipeline.score_table(preds)
    overall.to_csv(OUTPUTS / "backtest_scores.csv", index=False)
    by_h.to_csv(OUTPUTS / "backtest_scores_by_horizon.csv", index=False)
    by_turn.to_csv(OUTPUTS / "backtest_scores_by_turn.csv", index=False)

    log("live forecast (full-sample centre, SRF-era tails; DECISIONS.md D15)")
    fc_full, origin = pipeline.live_forecast(panel, weekly)
    fc_srf, _ = pipeline.live_forecast(panel, weekly, train_start=SRF_START)
    fc = combine_centre_tails(fc_full, fc_srf)
    fc_full.to_csv(OUTPUTS / "forecast_full_sample.csv", index=False)
    fc_srf.to_csv(OUTPUTS / "forecast_srf_era.csv", index=False)
    fc.to_csv(OUTPUTS / "forecast.csv", index=False)

    log("turn premia and year-end")
    prem = premia.premia_table(p, cal)
    prem.to_csv(OUTPUTS / "turn_premia.csv")
    premia.regime_summary(prem).to_csv(OUTPUTS / "turn_premia_by_regime.csv", index=False)
    premia.regime_summary(prem, "prem_sofr_p99_iorb").to_csv(OUTPUTS / "turn_premia_p99_by_regime.csv", index=False)
    ye = year_end_table(fc, cal)
    ye.to_csv(OUTPUTS / "year_end_forecast.csv")
    log("turn trade backtest (lend 1-week GC across each turn)")
    from src.turns import trade_backtest
    trades = trade_backtest.run(panel, weekly)
    trades.to_csv(OUTPUTS / "trade_backtest.csv", index=False)
    trade_backtest.summarize(trades).to_csv(OUTPUTS / "trade_backtest_summary.csv", index=False)
    iorb_now = float(panel["iorb"].dropna().iloc[-1])
    fut = futures_implications(fc, p, cal, iorb_now)

    summary = {
        "as_of_fixing": str(p.index[-1].date()), "forecast_origin": str(origin.date()),
        "iorb": iorb_now, "rrp_rate": float(panel["rrp_rate"].dropna().iloc[-1]),
        "last_sofr": float(p["sofr_rate"].iloc[-1]), "last_sofr_iorb": float(p["sofr_iorb"].iloc[-1]),
        "liquidity": liq_meta,
        "tga_validation": tga_scores.round(1).to_dict(orient="records"),
        "demand_curve": dc_summary, "demand_curve_meta": {k: float(v) for k, v in dc_meta.items()},
        "nyfed_rde_latest": (rde.iloc[-1][["rde_p50", "rde_p16", "rde_p84"]].to_dict() | {"date": str(rde.index[-1].date())}
                             if rde is not None and "date" not in rde.columns else None),
        "backtest": overall.round(4).to_dict(orient="records"),
        "backtest_by_turn": by_turn.round(4).to_dict(orient="records"),
        "year_end": ye.round(1).reset_index().astype({"date": str}).to_dict(orient="records"),
        "futures": fut,
    }
    with open(OUTPUTS / "summary.json", "w") as fh:
        json.dump(summary, fh, indent=2, default=str)

    log("dashboard")
    from src.viz import dashboard
    dashboard.build(OUTPUTS)
    log("done")


if __name__ == "__main__":
    main()
