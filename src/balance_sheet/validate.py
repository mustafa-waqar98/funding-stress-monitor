"""Out-of-sample validation of the TGA projection.

For each origin (the first business day of each month, 2023-03 to the latest
month with 60 business days of realized data), we project the TGA using only
information available at the origin:
  - TGA known through the previous business day (DTS lag)
  - auctions announced by the previous business day, the latest MSPD released,
    the SOMA holdings as of the latest Wednesday before the origin
  - the primary-flow model trained on the 3 years of DTS before the origin
and compare with the realized TGA 5, 10, 20, 40 and 60 business days later.

Variants, to see where the error comes from:
  model        - announced auctions, then the financing rule (bills absorb the
                 projected deficit), plus projected primary flows: the forecast
  constant_bills - same but bill sizes held constant (no financing rule)
  perfect_debt - realized DTS net debt cash + projected primary flows
  no_change    - TGA stays at its last known level (naive benchmark)
"""
import numpy as np
import pandas as pd

from src.balance_sheet import projection
from src.calendar.settlement import net_settlement
from src.data import nyfed

HORIZONS = [5, 10, 20, 40, 60]


def tga_backtest(panel, calendar, auctions, mspd, start="2023-03-01", horizon=60):
    p = panel[panel["tga_bn"].notna()]
    bd = calendar.index
    months = pd.date_range(start, p.index[-1], freq="MS")
    origins = [bd[bd.searchsorted(m)] for m in months]
    rows = []
    paths = []
    for t in origins:
        pos = bd.get_loc(t)
        if pos + horizon >= len(bd) or bd[pos + horizon] > p.index[-1]:
            break
        prev = bd[pos - 1]
        dates = bd[pos: pos + horizon + 1]          # flows on t .. t+horizon
        soma = nyfed.fetch_soma_treasury_holdings(asof=prev)
        ns = net_settlement(auctions, soma, prev, dates[-1], calendar, mspd)
        model = projection.fit_primary_model(p["primary_flow_bn"], calendar, end=t)
        prim = projection.predict_primary(model, calendar, dates)
        tga0 = p.loc[prev, "tga_bn"]
        proj = projection.project_tga(tga0, t, dates, ns["net_cash"], prim)
        financed, _ = projection.project_tga_financed(tga0, dates, ns, prim)
        perfect = projection.project_tga(tga0, t, dates, p["net_debt_cash_bn"].reindex(dates), prim)
        actual = p["tga_bn"].reindex(dates)
        df = pd.DataFrame({"origin": t, "date": dates, "h": np.arange(1, len(dates) + 1),
                           "actual": actual.values, "model": financed.values, "constant_bills": proj.values,
                           "perfect_debt": perfect.values, "no_change": tga0})
        paths.append(df)
    paths = pd.concat(paths, ignore_index=True)
    return paths


def tga_scores(paths):
    rows = []
    for h in HORIZONS:
        g = paths[paths["h"] == h].dropna(subset=["actual"])
        row = {"h": h, "n": len(g)}
        for v in ("model", "constant_bills", "perfect_debt", "no_change"):
            e = g[v] - g["actual"]
            row[f"mae_{v}"] = float(e.abs().mean())
            row[f"rmse_{v}"] = float(np.sqrt((e ** 2).mean()))
            row[f"bias_{v}"] = float(e.mean())
        rows.append(row)
    return pd.DataFrame(rows)
