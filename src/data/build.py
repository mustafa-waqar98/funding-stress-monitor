"""Build the daily panel from the raw downloads.

Output: data/processed/daily.parquet, one row per SOFR business day (plus the
EFFR-only days in early 2018), with:
  rates (percent):       sofr/tgcr/bgcr/effr rate and p1, p25, p75, p99, volumes ($bn)
  policy (percent):      iorb, rrp_rate (ON RRP offering/award), target_upper/lower
  spreads (bp):          sofr_iorb, tgcr_iorb, bgcr_iorb, effr_iorb, sofr_p99_iorb,
                         sofr_p1_iorb, tgcr_rrp, sofr_p99_p1 (dispersion)
  facilities ($bn):      rrp_bn (ON RRP take-up), rrp_gse_bn, rrp_mmf_bn, srf_bn
                         (overnight repo operations / SRF accepted)
  Treasury ($bn):        tga_bn (DTS closing balance), net_debt_cash_bn, primary_flow_bn,
                         tax receipts
  H.4.1 ($bn):           reserves_wed_bn and friends, forward-filled from Wednesdays
                         (these are NOT what was known each day; features.py uses
                         release dates), reserves_est_bn (daily estimate, see below)

Daily reserves estimate: the H.4.1 gives reserves only on Wednesdays. Between
Wednesdays, the two big daily-known drivers are the TGA and ON RRP, so
    reserves_est(t) = reserves(Wed) - [TGA(t) - TGA(Wed)] - [RRP(t) - RRP(Wed)]
where Wed is the latest Wednesday on or before t. This is the standard desk
approximation; it ignores daily moves in currency, SRF, and Fed asset purchases.
"""
import numpy as np
import pandas as pd

from src.config import DATA_PROCESSED
from src.data import fred, nyfed, treasury


def _spread_bp(a, b):
    return (a - b) * 100.0


def build_daily(refresh=False):
    ny = nyfed.fetch_all(refresh=refresh)
    fr = fred.fetch_all(refresh=refresh)
    tr = treasury.fetch_all(refresh=refresh)

    rates = ny["reference_rates"].copy()
    rates = rates[rates["sofr_rate"].notna() | rates["effr_rate"].notna()]

    panel = rates.join(fr["daily"][["iorb", "rrp_rate", "target_upper", "target_lower"]], how="left")
    # The ON RRP offering rate is a policy setting: forward fill across days with
    # no take-up (FRED leaves the award rate blank on those days).
    panel["rrp_rate"] = panel["rrp_rate"].ffill()
    panel["iorb"] = panel["iorb"].ffill()

    rrp = ny["rrp_operations"]
    # Days with no operation (Good Friday and other bond-market closures when EFFR is
    # still published) carry the previous day's balance, not zero.
    panel["rrp_bn"] = rrp["rrp_accepted_bn"].reindex(panel.index).ffill().fillna(0.0)
    for col in ("rrp_gse_bn", "rrp_mmf_bn", "rrp_counterparties"):
        if col in rrp:
            panel[col] = rrp[col].reindex(panel.index)
    repo = ny["repo_operations"]
    panel["srf_bn"] = repo["repo_on_accepted_bn"].reindex(panel.index).fillna(0.0)
    panel["repo_term_bn"] = repo["repo_term_accepted_bn"].reindex(panel.index).fillna(0.0)

    tga = tr["tga"]
    panel["tga_bn"] = tga["tga_close_bn"].reindex(panel.index)
    flows = tr["dts_flows"]
    for col in ("debt_cash_issues_bn", "debt_cash_redemptions_bn", "primary_flow_bn",
                "withheld_taxes_bn", "corporate_taxes_bn", "individual_nonwithheld_taxes_bn",
                "total_deposits_bn", "total_withdrawals_bn"):
        if col in flows:
            panel[col] = flows[col].reindex(panel.index)
    panel["net_debt_cash_bn"] = panel["debt_cash_issues_bn"] - panel["debt_cash_redemptions_bn"]

    # Spreads in basis points.
    for name in ("sofr", "tgcr", "bgcr", "effr"):
        panel[f"{name}_iorb"] = _spread_bp(panel[f"{name}_rate"], panel["iorb"])
    panel["sofr_p99_iorb"] = _spread_bp(panel["sofr_p99"], panel["iorb"])
    panel["sofr_p1_iorb"] = _spread_bp(panel["sofr_p1"], panel["iorb"])
    panel["tgcr_rrp"] = _spread_bp(panel["tgcr_rate"], panel["rrp_rate"])
    panel["sofr_p99_p1"] = _spread_bp(panel["sofr_p99"], panel["sofr_p1"])

    # H.4.1 weekly items, forward filled onto days (for charts and the identity).
    weekly = fr["weekly"]
    wk_cols = [c for c in weekly.columns if c.endswith("_bn")]
    wk = weekly[wk_cols].reindex(panel.index.union(weekly.index)).ffill().reindex(panel.index)
    panel = panel.join(wk)
    panel["h41_wed"] = weekly.index.to_series().reindex(panel.index.union(weekly.index)).ffill().reindex(panel.index)

    # Daily reserves estimate anchored on the latest Wednesday.
    tga_wed = panel["tga_bn"].reindex(panel["h41_wed"]).values
    rrp_wed = panel["rrp_bn"].reindex(panel["h41_wed"]).values
    panel["reserves_est_bn"] = (panel["reserves_wed_bn"]
                                - (panel["tga_bn"].ffill() - tga_wed)
                                - (panel["rrp_bn"] - rrp_wed))
    # Where the Wednesday anchor is missing from the daily data (holiday), fall back.
    panel["reserves_est_bn"] = panel["reserves_est_bn"].fillna(panel["reserves_wed_bn"])

    # Scale reserves by bank assets and GDP (both forward filled; the forecast
    # uses release dates instead).
    gdp = fr["quarterly"]["gdp_bn"]
    gdp_daily = gdp.reindex(panel.index.union(gdp.index)).ffill().reindex(panel.index)
    panel["gdp_bn"] = gdp_daily
    panel["reserves_to_assets"] = 100 * panel["reserves_est_bn"] / panel["bank_assets_bn"]
    panel["reserves_to_gdp"] = 100 * panel["reserves_est_bn"] / panel["gdp_bn"]

    panel.index.name = "date"
    panel = panel.sort_index()
    panel.to_parquet(DATA_PROCESSED / "daily.parquet")
    weekly.to_parquet(DATA_PROCESSED / "weekly.parquet")
    return panel, weekly


def load_daily():
    return (pd.read_parquet(DATA_PROCESSED / "daily.parquet"),
            pd.read_parquet(DATA_PROCESSED / "weekly.parquet"))


if __name__ == "__main__":
    p, w = build_daily()
    print(p.shape, p.index.min().date(), p.index.max().date())
    print(p[["sofr_rate", "iorb", "sofr_iorb", "sofr_p99_iorb", "rrp_bn", "tga_bn", "reserves_est_bn"]].tail())
