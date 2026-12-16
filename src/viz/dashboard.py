"""Build outputs/dashboard.html: the story in six charts, each titled with its takeaway.

Order: (1) how reserves, the TGA and ON RRP fit together, (2) the reserve demand
curve and where we sit, (3) the calendar of liquidity drains ahead, (4) the
model's out-of-sample record, (5) the forward SOFR-IORB distribution with
year-end highlighted, (6) turn premia history by regime.

Design rules (dataviz skill): one y-axis per chart, thin marks, recessive grid,
validated categorical slots in fixed order (blue, orange, aqua), text in text
colors, a legend plus direct labels for few series, hover on every chart, and
a table view for the numbers that matter.
"""
import json

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from src.config import DATA_PROCESSED

BLUE, ORANGE, AQUA = "#257de0", "#f47230", "#00b894"
GREY, DARK, MID = "#9c9c9c", "#191919", "#666666"
GRID = "#ececec"
FONT = "Inter, -apple-system, Segoe UI, Helvetica, Arial, sans-serif"


def _wrap(text, width=125):
    """Break a long subtitle into lines so it is not cut off."""
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    lines.append(cur)
    return "<br>".join(lines)


def _layout(fig, title, subtitle, height=420, extra_top=0):
    subtitle = _wrap(subtitle)
    n_lines = subtitle.count("<br>") + 1
    title = _wrap(title, 105).replace("<br>", "</b><br><b>")
    n_lines += title.count("<br>")
    fig.update_layout(
        title={"text": f"<b>{title}</b><br><span style='font-size:13px;color:{MID}'>{subtitle}</span>",
               "x": 0, "xanchor": "left", "font": {"size": 17, "color": DARK}},
        font={"family": FONT, "size": 12, "color": DARK},
        plot_bgcolor="white", paper_bgcolor="white", height=height,
        margin={"l": 60, "r": 30, "t": 70 + 18 * n_lines + extra_top, "b": 50},
        hovermode="x unified",
        legend={"orientation": "h", "y": -0.15, "x": 0, "font": {"color": MID}},
    )
    fig.update_xaxes(showgrid=False, linecolor="#cfcfcf", ticks="outside", tickcolor="#cfcfcf")
    fig.update_yaxes(gridcolor=GRID, zeroline=False, linecolor="#cfcfcf")
    return fig


def chart_plumbing(panel):
    p = panel[panel.index >= "2019-01-01"]
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, vertical_spacing=0.06,
                        subplot_titles=("Reserves (daily estimate), $bn", "Treasury General Account, $bn",
                                        "ON RRP take-up, $bn"))
    fig.add_trace(go.Scatter(x=p.index, y=p["reserves_est_bn"], name="Reserves", line={"color": BLUE, "width": 2},
                             hovertemplate="%{y:,.0f}bn"), 1, 1)
    fig.add_trace(go.Scatter(x=p.index, y=p["tga_bn"], name="TGA", line={"color": ORANGE, "width": 2},
                             hovertemplate="%{y:,.0f}bn"), 2, 1)
    fig.add_trace(go.Scatter(x=p.index, y=p["rrp_bn"], name="ON RRP", line={"color": AQUA, "width": 2},
                             hovertemplate="%{y:,.0f}bn"), 3, 1)
    for ann in fig.layout.annotations:
        ann.update(x=0, xanchor="left", font={"size": 12, "color": MID})
    last = p.dropna(subset=["reserves_est_bn"]).iloc[-1]
    title = (f"The ON RRP buffer is gone (${last['rrp_bn']:.1f}bn), so every dollar into the TGA "
             f"now comes straight out of reserves")
    sub = ("2022-24: the TGA rebuild and QT were absorbed by money funds leaving the ON RRP. "
           f"Since mid-2025 that cushion is empty and reserves (${last['reserves_est_bn']:,.0f}bn) take the hit.")
    _layout(fig, title, sub, height=680, extra_top=30)
    fig.update_layout(showlegend=False, hovermode="x")
    return fig


def chart_demand_curve(summary, dc_weekly):
    f = dc_weekly.copy()
    f.index = pd.to_datetime(f.index)
    fit = summary["demand_curve"]["effr_iorb"]
    t_now = summary["demand_curve_meta"]["t_now"]
    groups = [("2018-20: scarce-ish", f.index < "2020-03-01", ORANGE),
              ("2020-25: abundant / ON RRP buffer", (f.index >= "2020-03-01") & (f.index < "2025-07-01"), GREY),
              ("2025-26: ON RRP drained", f.index >= "2025-07-01", BLUE)]
    fig = go.Figure()
    for name, mask, color in groups:
        g = f[mask]
        fig.add_trace(go.Scatter(x=g["x_assets"], y=g["effr_iorb"], mode="markers", name=name,
                                 marker={"size": 8, "color": color, "opacity": 0.75,
                                         "line": {"color": "white", "width": 1}},
                                 customdata=np.array(g.index.strftime("%Y-%m-%d")),
                                 hovertemplate="week %{customdata}<br>reserves/bank assets %{x:.1f}%<br>EFFR-IORB %{y:.1f}bp<extra></extra>"))
    xs = np.linspace(7.5, 19, 200)
    ys = fit["a"] + fit["b"] * np.exp(-fit["c"] * (xs - fit["shift"] * t_now))
    fig.add_trace(go.Scatter(x=xs, y=ys, mode="lines", name="Fitted curve, today's position",
                             line={"color": DARK, "width": 2}, hoverinfo="skip"))
    x_now, x_steep = fit["x_now"], fit["x_steep"]
    x_proj = fit.get("x_projected_min", x_now)
    for x, label, dash, ypos in ((x_steep, f"steep point {x_steep:.1f}%", "dot", 0.97),
                                 (x_now, f"today {x_now:.1f}%", "solid", 0.89),
                                 (x_proj, f"projected low {x_proj:.1f}%", "dash", 0.81)):
        fig.add_vline(x=x, line={"color": MID, "width": 1, "dash": dash})
        fig.add_annotation(x=x, y=ypos, yref="paper", text=label, showarrow=False, bgcolor="white",
                           font={"size": 11, "color": MID}, xanchor="left")
    cushion = fit["cushion_bn"]
    where = "below" if cushion < 0 else "above"
    title = (f"Reserves sit {abs(x_now - x_steep):.1f}pp of bank assets {where} the steep point "
             f"(${abs(cushion):,.0f}bn): each 1pp drained now costs ~{abs(fit['slope_now']):.1f}bp")
    sub = ("Weekly median EFFR-IORB on non-month-end days vs reserves / commercial bank assets (the NY Fed's "
           "measure). Curve: spread = a + b·exp(-c·x). Steep point: slope below -1bp per pp. "
           "Fed funds is a thin market now, so the repo spreads in the next charts move more.")
    _layout(fig, title, sub, height=520)
    fig.update_layout(hovermode="closest")
    fig.update_xaxes(title="Reserves / commercial bank assets, %", autorange="reversed")
    fig.update_yaxes(title="EFFR - IORB, bp")
    return fig


def chart_elasticity(rolling, rde):
    fig = go.Figure()
    r = rolling.dropna()
    fig.add_trace(go.Scatter(x=r.index, y=r.values, name="This model: rolling 2-year curve slope (EFFR-IORB)",
                             line={"color": BLUE, "width": 2}, hovertemplate="%{y:.2f} bp per pp"))
    if rde is not None:
        d = rde[rde.index >= "2018-01-01"]
        fig.add_trace(go.Scatter(x=d.index, y=d["rde_p84"], line={"width": 0}, showlegend=False, hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=d.index, y=d["rde_p16"], fill="tonexty", fillcolor="rgba(244,114,48,0.15)",
                                 line={"width": 0}, name="NY Fed 68% band", hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=d.index, y=d["rde_p50"], name="NY Fed reserve demand elasticity (median)",
                                 line={"color": ORANGE, "width": 2}, hovertemplate="%{y:.2f} bp per pp"))
    fig.add_hline(y=0, line={"color": "#cfcfcf", "width": 1})
    last_rde = rde["rde_p50"].iloc[-1] if rde is not None else np.nan
    title = (f"Both measures say the curve slopes down again, but the NY Fed reads it as mild ({last_rde:.2f}bp per pp) "
             f"while the 2-year fit says {r.iloc[-1]:.1f}bp")
    sub = ("Slope = bp change in the fed funds-IORB spread for a rise in reserves equal to 1% of bank assets. "
           "More negative = steeper = scarcer. The NY Fed uses daily confidential reserves and an IV-style "
           "time-varying model; ours is a simple rolling exponential fit on weekly public data.")
    _layout(fig, title, sub, height=420)
    fig.update_yaxes(title="bp per pp of bank assets")
    return fig


def chart_calendar(liq, cal, summary):
    l = liq.copy()
    l.index = pd.to_datetime(l.index)
    l = l.iloc[:60]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, vertical_spacing=0.1, row_heights=[0.55, 0.45],
                        subplot_titles=("Net Treasury cash settlement per day, $bn (positive = drains reserves)",
                                        "Projected reserves, $bn, by reserve-management-purchase pace"))
    announced_until = pd.Timestamp(summary["liquidity"]["announced_until"])
    colors = [BLUE if d <= announced_until else "rgba(37,125,224,0.45)" for d in l.index]
    fig.add_trace(go.Bar(x=l.index, y=l["net_debt_total"], marker={"color": colors, "line": {"width": 0}},
                         name="Net settlement (solid = announced, faded = projected)",
                         hovertemplate="%{x|%a %d %b}: %{y:+.0f}bn<extra></extra>"), 1, 1)
    tax = cal.reindex(l.index)
    for d in l.index[(tax["tax_day"] == 1).values]:
        fig.add_annotation(x=d, y=1, yref="y domain", text="tax date", showarrow=False,
                           font={"size": 10, "color": MID}, row=1, col=1)
    for d in l.index[(tax["month_end"] == 1).values]:
        lab = {"year_end": "year-end", "quarter_end": "quarter-end", "month_end": "month-end"}[tax.loc[d, "turn_type"]]
        fig.add_vline(x=d, line={"color": "#d9d9d9", "width": 1})
        fig.add_annotation(x=d, y=0.92, yref="y domain", text=lab, showarrow=False,
                           font={"size": 10, "color": MID}, row=1, col=1)
    for col, name, color, dash in (("reserves_rmp_0", "no RMPs", GREY, "dot"),
                                   ("reserves_rmp_10", "$10bn/month (base)", BLUE, "solid"),
                                   ("reserves_rmp_40", "$40bn/month", AQUA, "dash")):
        fig.add_trace(go.Scatter(x=l.index, y=l[col], name=name, line={"color": color, "width": 2, "dash": dash},
                                 hovertemplate="%{y:,.0f}bn"), 2, 1)
    for ann in fig.layout.annotations:
        if ann.text and ann.text.startswith(("Net Treasury", "Projected reserves")):
            ann.update(x=0, xanchor="left", font={"size": 12, "color": MID})
    big = l["net_debt_total"].nlargest(3)
    big_txt = ", ".join(f"{d:%b %d} (+${v:.0f}bn)" for d, v in big.items())
    low = l["reserves_rmp_10"].idxmin()
    title = f"The biggest known drains ahead: {big_txt}; reserves bottom near ${l['reserves_rmp_10'].min():,.0f}bn on {low:%b %d}"
    sub = ("Announced auctions are exact; later ones are rolled forward on their usual cadence, with bills sized to fund "
           "the projected deficit. Maturities from the MSPD net of Fed SOMA holdings. Taxes and spending from a "
           "calendar regression on the Daily Treasury Statement.")
    _layout(fig, title, sub, height=700, extra_top=30)
    return fig


def chart_track_record(by_h, by_turn):
    b = by_h[by_h["target_name"] == "sofr_iorb"].copy()
    names = {"qr": "Quantile model", "last_value": "Last value", "same_day_last_mo": "Same day last month",
             "last_turn": "Last comparable turn"}
    colors = {"qr": BLUE, "last_value": GREY, "same_day_last_mo": ORANGE, "last_turn": AQUA}
    order = ["1-5", "6-20", "21-40", "41-60"]
    fig = go.Figure()
    for m in ("qr", "same_day_last_mo", "last_value", "last_turn"):
        g = b[b["model"] == m].set_index("h_bucket").reindex(order)
        fig.add_trace(go.Bar(x=[f"{h} days" for h in order], y=g["pinball_avg"], name=names[m],
                             marker={"color": colors[m], "line": {"color": "white", "width": 2}},
                             hovertemplate=names[m] + ": %{y:.3f}bp<extra></extra>"))
    t = by_turn[by_turn["target_name"] == "sofr_iorb"].set_index(["model", "is_turn"])["pinball_avg"]
    best_bench_turn = min(t[(m, "turn")] for m in ("last_value", "same_day_last_mo", "last_turn"))
    gain_turn = 1 - t[("qr", "turn")] / best_bench_turn
    tot = b.groupby("model").apply(lambda g: np.average(g["pinball_avg"], weights=g["n"]))
    gain = 1 - tot["qr"] / tot.drop(["qr", "qr_raw", "gbm"], errors="ignore").min()
    title = (f"Out of sample (2022-26) the model cuts pinball loss {gain:.0%} vs the best naive rule, "
             f"and {gain_turn:.0%} on month-end turns")
    sub = ("Average pinball loss across the 1st-99th quantiles of SOFR-IORB (bp, lower is better), expanding window "
           "with quarterly refits, origins every 5th business day. Benchmarks get error bands from their own "
           "past errors so they are scored on the same footing.")
    _layout(fig, title, sub, height=440)
    fig.update_layout(barmode="group", bargap=0.25, bargroupgap=0.05, hovermode="x unified")
    fig.update_yaxes(title="Pinball loss, bp")
    return fig


def chart_forecast(fc, panel, summary):
    s = fc[fc["target_name"] == "sofr_iorb"].copy()
    s["target"] = pd.to_datetime(s["target"])
    s = s.set_index("target")
    p99 = fc[fc["target_name"] == "sofr_p99_iorb"].copy()
    p99["target"] = pd.to_datetime(p99["target"])
    p99 = p99.set_index("target")
    hist = panel[panel["sofr_rate"].notna()].iloc[-45:]
    fig = go.Figure()
    for lo, hi, alpha, name in (("q01", "q99", 0.10, "1st-99th pct"), ("q05", "q95", 0.18, "5th-95th pct"),
                                ("q25", "q75", 0.32, "25th-75th pct")):
        fig.add_trace(go.Scatter(x=s.index, y=s[hi], line={"width": 0}, showlegend=False, hoverinfo="skip"))
        fig.add_trace(go.Scatter(x=s.index, y=s[lo], fill="tonexty", fillcolor=f"rgba(37,125,224,{alpha})",
                                 line={"width": 0}, name=f"Forecast {name}", hoverinfo="skip"))
    fig.add_trace(go.Scatter(x=s.index, y=s["q50"], name="Forecast median", line={"color": BLUE, "width": 2},
                             customdata=np.stack([s["q05"], s["q95"], s["q99"]], axis=1),
                             hovertemplate="median %{y:.1f}bp<br>5-95%: %{customdata[0]:.1f} to %{customdata[1]:.1f}"
                                           "<br>99th: %{customdata[2]:.1f}<extra></extra>"))
    fig.add_trace(go.Scatter(x=p99.index, y=p99["q50"], name="Forecast 99th percentile of SOFR volume (median)",
                             line={"color": ORANGE, "width": 2, "dash": "dot"},
                             hovertemplate="p99 print %{y:.1f}bp<extra></extra>"))
    fig.add_trace(go.Scatter(x=hist.index, y=hist["sofr_iorb"], name="Realized SOFR-IORB",
                             line={"color": DARK, "width": 2}, hovertemplate="%{y:.0f}bp"))
    fig.add_trace(go.Scatter(x=hist.index, y=hist["sofr_p99_iorb"], name="Realized 99th pct of volume",
                             line={"color": ORANGE, "width": 1.5}, opacity=0.6, hovertemplate="%{y:.0f}bp"))
    fig.add_hline(y=0, line={"color": "#bdbdbd", "width": 1})
    fig.add_annotation(x=s.index[0], y=0, text="IORB", showarrow=False, xanchor="right", yanchor="bottom",
                       font={"size": 10, "color": MID})
    ye = pd.Timestamp("2026-12-31")
    if ye in s.index:
        fig.add_vrect(x0=ye - pd.Timedelta(hours=12), x1=ye + pd.Timedelta(hours=12),
                      fillcolor="rgba(244,114,48,0.10)", line_width=0)
        r = s.loc[ye]
        fig.add_annotation(x=ye, y=r["q95"], text=f"<b>Dec 31</b>: median {r['q50']:+.0f}bp, 95th {r['q95']:+.0f}bp",
                           showarrow=True, arrowhead=0, ax=60, ay=-40, font={"size": 12, "color": DARK},
                           bgcolor="white")
        title = (f"Year-end: SOFR is expected to print {r['q50']:+.0f}bp vs IORB on Dec 31 "
                 f"(90% band {r['q05']:+.0f} to {r['q95']:+.0f}bp), then fall back in January")
    else:
        title = "Forward SOFR-IORB distribution"
    sub = ("Quantile regression on calendar features, the last comparable turn premia and ON RRP/SRF usage; "
           "tails widened with recent out-of-sample errors. Assumes no change in IORB (next FOMC late January).")
    _layout(fig, title, sub, height=520)
    fig.update_yaxes(title="bp vs IORB")
    return fig


def chart_premia(prem):
    pr = prem.copy()
    pr.index = pd.to_datetime(pr.index)
    fig = go.Figure()
    for tt, color, name, size in (("month_end", GREY, "Month-end", 7), ("quarter_end", BLUE, "Quarter-end", 10),
                                  ("year_end", ORANGE, "Year-end", 13)):
        g = pr[pr["turn_type"] == tt]
        fig.add_trace(go.Scatter(x=g.index, y=g["prem_sofr_iorb"], mode="markers", name=name,
                                 marker={"color": color, "size": size, "line": {"color": "white", "width": 1}},
                                 hovertemplate="%{x|%d %b %Y}: %{y:+.1f}bp<extra>" + name + "</extra>"))
    for name, a, b in (("Scarce-ish", "2018-04-01", "2020-02-29"), ("QE ramp", "2020-03-01", "2021-03-31"),
                       ("ON RRP buffer", "2021-04-01", "2025-06-30"), ("ON RRP drained", "2025-07-01", "2026-12-31")):
        fig.add_annotation(x=pd.Timestamp(a) + (pd.Timestamp(b) - pd.Timestamp(a)) / 2, y=1.0, yref="paper",
                           text=name, showarrow=False, font={"size": 11, "color": MID})
        fig.add_vline(x=pd.Timestamp(a), line={"color": "#e3e3e3", "width": 1})
    ye = pr[pr["turn_type"] == "year_end"]["prem_sofr_iorb"]
    title = (f"Turn premia were near zero with the ON RRP buffer and are back: year-end 2025 cost "
             f"{ye.iloc[-1]:+.0f}bp vs {ye.loc['2018-12-31'] if '2018-12-31' in ye.index.strftime('%Y-%m-%d') else np.nan:+.0f}bp in 2018")
    sub = ("Premium = SOFR-IORB on the turn minus its median over the 10 business days ending 3 days before. "
           "Quarter- and year-ends cost more because foreign banks window-dress balance sheets on those dates.")
    _layout(fig, title, sub, height=440)
    fig.update_layout(hovermode="closest")
    fig.update_yaxes(title="Turn premium, bp")
    return fig


def _table(df, fmt="{:.1f}"):
    head = "".join(f"<th>{c}</th>" for c in [df.index.name or ""] + list(df.columns))
    rows = []
    for idx, r in df.iterrows():
        cells = "".join(f"<td>{fmt.format(v) if isinstance(v, (int, float, np.floating)) and pd.notna(v) else v}</td>"
                        for v in r.values)
        rows.append(f"<tr><td>{idx}</td>{cells}</tr>")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{''.join(rows)}</tbody></table>"


def build(outputs):
    panel = pd.read_parquet(DATA_PROCESSED / "daily.parquet")
    summary = json.load(open(outputs / "summary.json"))
    liq = pd.read_csv(outputs / "liquidity_projection.csv", index_col=0, parse_dates=True)
    cal = pd.read_csv(outputs / "calendar.csv", index_col=0, parse_dates=True)
    fc = pd.read_csv(outputs / "forecast.csv")
    by_h = pd.read_csv(outputs / "backtest_scores_by_horizon.csv")
    by_turn = pd.read_csv(outputs / "backtest_scores_by_turn.csv")
    prem = pd.read_csv(outputs / "turn_premia.csv", index_col=0)
    dcw = pd.read_csv(outputs / "demand_curve_weekly.csv", index_col=0)
    rolling = pd.read_csv(outputs / "demand_curve_rolling_slope.csv", index_col=0, parse_dates=True)["slope"]
    try:
        from src.data import fred
        rde = fred.fetch_nyfed_rde()
        if "date" in rde.columns:
            rde = rde.set_index("date")
        rde.index = pd.to_datetime(rde.index)
    except Exception:
        rde = None

    figs = [
        ("1. The plumbing", chart_plumbing(panel)),
        ("2. Where we sit on the reserve demand curve", chart_demand_curve(summary, dcw)),
        ("", chart_elasticity(rolling, rde)),
        ("3. The calendar of known liquidity drains", chart_calendar(liq, cal, summary)),
        ("4. Out-of-sample track record", chart_track_record(by_h, by_turn)),
        ("5. The forward SOFR distribution", chart_forecast(fc, panel, summary)),
        ("6. Turn premia by regime", chart_premia(prem)),
    ]
    ye = pd.read_csv(outputs / "year_end_forecast.csv", index_col=0)
    ye.index = pd.to_datetime(ye.index).strftime("%a %d %b")
    ye_tbl = ye[["sofr_iorb_q05", "sofr_iorb_q25", "sofr_iorb_q50", "sofr_iorb_q75", "sofr_iorb_q95",
                 "tgcr_iorb_q50", "sofr_p99_iorb_q50"]]
    ye_tbl.columns = ["SOFR-IORB 5th", "25th", "median", "75th", "95th", "TGCR-IORB median",
                      "SOFR 99th-pct print, median"]
    ye_tbl.index.name = "date"

    dc = summary["demand_curve"]["effr_iorb"]
    s_ye = ye.loc[pd.Timestamp("2026-12-31").strftime("%a %d %b")] if pd.Timestamp("2026-12-31").strftime("%a %d %b") in ye.index else None
    tiles = [
        ("Last SOFR - IORB", f"{summary['last_sofr_iorb']:+.0f}bp", f"SOFR {summary['last_sofr']:.2f}% on {summary['as_of_fixing']}, IORB {summary['iorb']:.2f}%"),
        ("Dec 31 forecast", f"{s_ye['sofr_iorb_q50']:+.0f}bp" if s_ye is not None else "n/a",
         f"95th pct {s_ye['sofr_iorb_q95']:+.0f}bp, 99th {s_ye['sofr_iorb_q99']:+.0f}bp" if s_ye is not None else ""),
        ("Reserves", f"${summary['liquidity']['reserves0']:,.0f}bn", f"{dc['x_now']:.1f}% of bank assets"),
        ("Past the steep point by" if dc["cushion_bn"] < 0 else "Cushion to steep point",
         f"${abs(dc['cushion_bn']):,.0f}bn", f"steep point at {dc['x_steep']:.1f}% of bank assets (EFFR curve)"),
        ("ON RRP", f"${summary['liquidity']['rrp0']:.1f}bn", "the buffer is empty"),
    ]
    tile_html = "".join(f"<div class='tile'><div class='tl'>{a}</div><div class='tv'>{b}</div><div class='ts'>{c}</div></div>"
                        for a, b, c in tiles)
    parts = []
    for i, (section, fig) in enumerate(figs):
        if section:
            parts.append(f"<h2>{section}</h2>")
        parts.append(fig.to_html(full_html=False, include_plotlyjs="cdn" if i == 0 else False,
                                 config={"displaylogo": False, "responsive": True}))
        if section.startswith("5."):
            parts.append("<h3>Year-end window, bp vs IORB (table view)</h3>" + _table(ye_tbl))
    html = f"""<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><title>Funding Stress Monitor</title>
<meta name="viewport" content="width=device-width, initial-scale=1">
<style>
body {{ font-family: {FONT}; color: {DARK}; background: #fafafa; margin: 0; }}
main {{ max-width: 1100px; margin: 0 auto; padding: 28px 24px 60px; background: white; }}
h1 {{ font-size: 26px; margin: 0 0 4px; }}
.lede {{ color: {MID}; font-size: 15px; margin: 0 0 20px; max-width: 820px; line-height: 1.45; }}
h2 {{ font-size: 13px; text-transform: uppercase; letter-spacing: .06em; color: {MID}; margin: 40px 0 0;
      border-top: 1px solid #e6e6e6; padding-top: 16px; }}
h3 {{ font-size: 14px; color: {MID}; margin: 8px 0; }}
.tiles {{ display: grid; grid-template-columns: repeat(5, 1fr); gap: 12px; margin: 10px 0 10px; }}
.tile {{ border: 1px solid #e6e6e6; border-radius: 8px; padding: 12px 14px; }}
.tl {{ font-size: 12px; color: {MID}; }} .tv {{ font-size: 26px; font-weight: 600; margin: 4px 0; }}
.ts {{ font-size: 11.5px; color: {MID}; }}
table {{ border-collapse: collapse; font-size: 13px; margin: 6px 0 10px; }}
th, td {{ padding: 5px 10px; border-bottom: 1px solid #eee; text-align: right; }}
th:first-child, td:first-child {{ text-align: left; }} th {{ color: {MID}; font-weight: 500; }}
.foot {{ color: {MID}; font-size: 12px; margin-top: 30px; line-height: 1.5; }}
@media (max-width: 800px) {{ .tiles {{ grid-template-columns: repeat(2, 1fr); }} }}
</style></head><body><main>
<h1>Funding Stress Monitor</h1>
<p class="lede">Where SOFR prints relative to IORB over the next three months, and why. Most of the drivers of repo
pressure (turns, tax dates, Treasury settlements) are on the calendar. The rest is how close reserves are to
the steep part of the demand curve. Data through {summary['as_of_fixing']}; forecast made at the close of
{summary['forecast_origin']}.</p>
<div class="tiles">{tile_html}</div>
{''.join(parts)}
<p class="foot">Sources: NY Fed Markets API (reference rates, ON RRP, repo operations, SOMA), NY Fed Reserve Demand
Elasticity, U.S. Treasury Fiscal Data (Daily Treasury Statement, auctions, MSPD) and TreasuryDirect, FRED (H.4.1, H.8, IORB,
GDP). Conventions: spreads in bp, ACT/360. See README.md, DECISIONS.md and RESULTS.md for methods and limitations.</p>
</main></body></html>"""
    (outputs / "dashboard.html").write_text(html)
    return outputs / "dashboard.html"
