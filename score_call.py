"""Score the frozen year-end forecast against the actual prints.

Run on or after 5 January 2027 (the Dec 31 fixing is published on Jan 4 at 8am ET;
the Jan 8 fixing on Jan 11):
    python3 score_call.py

What it does:
  1. Checks that the frozen forecast file has not been edited (SHA-256 checksum).
  2. Downloads the actual SOFR, TGCR and SOFR 99th-percentile prints from the NY Fed
     for Dec 21 2026 to Jan 8 2027, and IORB from FRED.
  3. For each print, finds the percentile of the forecast distribution it landed in,
     by linear interpolation between the forecast quantiles (1st, 5th, 25th, 50th,
     75th, 95th, 99th). Prints outside the 1st-99th range are reported as "<1" or ">99".
  4. Scores the falsifiable call for Dec 31 and writes CALL_RESULT.md.

The call (Substack, Research Notes 3): SOFR on Dec 31 2026 prints at IORB+10bp.
Right if within IORB+3 to IORB+18bp (the forecast's interquartile range); wrong if
below IORB+0bp or above IORB+40bp; in between it is "inside the 90% band, outside the IQR".
"""
import hashlib
import sys

import numpy as np
import pandas as pd

from src.config import ROOT
from src.data import fred, nyfed

FROZEN = ROOT / "forecasts" / "frozen_forecast_2026-12-15.csv"
CHECKSUM = ROOT / "forecasts" / "frozen_forecast_2026-12-15.sha256"
START, END = "2026-12-21", "2027-01-08"
QUANTILES = [1, 5, 25, 50, 75, 95, 99]
TARGETS = {"sofr_iorb": ("sofr_rate", "SOFR"),
           "tgcr_iorb": ("tgcr_rate", "TGCR"),
           "sofr_p99_iorb": ("sofr_p99", "SOFR 99th pct of volume")}


def check_frozen():
    expected = CHECKSUM.read_text().split()[0]
    actual = hashlib.sha256(FROZEN.read_bytes()).hexdigest()
    if actual != expected:
        sys.exit(f"Frozen forecast was modified (sha256 {actual} != {expected}). Refusing to score.")


def percentile_of(value, qvals):
    """Where `value` falls in a distribution given by its quantiles (percent)."""
    if np.isnan(value):
        return np.nan, "not yet published"
    if value < qvals[0]:
        return 0.5, "<1"
    if value > qvals[-1]:
        return 99.5, ">99"
    pct = float(np.interp(value, qvals, QUANTILES))
    return pct, f"{pct:.0f}"


def score(actual_rates, iorb):
    fc = pd.read_csv(FROZEN, parse_dates=["target"])
    fc = fc[(fc["target"] >= START) & (fc["target"] <= END)]
    rows = []
    for tname, (col, label) in TARGETS.items():
        f = fc[fc["target_name"] == tname].set_index("target")
        for d, r in f.iterrows():
            rate = actual_rates[col].get(d, np.nan)
            spread = (rate - iorb.get(d, np.nan)) * 100 if pd.notna(rate) else np.nan
            qvals = r[[f"q{q:02d}" for q in QUANTILES]].astype(float).values
            pct, txt = percentile_of(spread, qvals)
            rows.append({"rate": label, "date": d.date(), "actual_pct": rate, "actual_bp": spread,
                         "forecast_median_bp": r["q50"], "forecast_5_95": f"{r['q05']:+.1f} to {r['q95']:+.1f}",
                         "percentile": txt, "pct_value": pct})
    return pd.DataFrame(rows)


def verdict(table):
    row = table[(table["rate"] == "SOFR") & (table["date"] == pd.Timestamp("2026-12-31").date())]
    if row.empty or np.isnan(row["actual_bp"].iloc[0]):
        return "PENDING: the Dec 31 fixing is not published yet (it comes out on Jan 4 at 8:00 ET)."
    x = row["actual_bp"].iloc[0]
    if 3 <= x <= 18:
        return f"RIGHT: SOFR printed IORB{x:+.0f}bp, inside the +3 to +18bp range called."
    if x < 0 or x > 40:
        return f"WRONG: SOFR printed IORB{x:+.0f}bp, outside the 0 to +40bp range."
    return f"PARTLY RIGHT: SOFR printed IORB{x:+.0f}bp, outside the +3 to +18bp range but inside the 90% band."


def main():
    check_frozen()
    rates = nyfed.fetch_reference_rates(refresh=True)
    iorb = fred.fetch_all(refresh=True)["daily"]["iorb"]
    table = score(rates, iorb)
    v = verdict(table)
    done = table.dropna(subset=["actual_bp"])
    lines = ["# Year-end 2026 call: result", "",
             f"Scored on {pd.Timestamp.today().date()} against the frozen forecast made at the close of 2026-12-15 "
             f"(`{FROZEN.relative_to(ROOT)}`, checksum verified).", "", f"**{v}**", ""]
    if len(done):
        for label in done["rate"].unique():
            g = done[done["rate"] == label]
            inside90 = ((g["pct_value"] >= 5) & (g["pct_value"] <= 95)).mean()
            inside50 = ((g["pct_value"] >= 25) & (g["pct_value"] <= 75)).mean()
            lines.append(f"- {label}: {len(g)} prints scored; {inside50:.0%} inside the forecast 25th-75th, "
                         f"{inside90:.0%} inside the 5th-95th (expected 50% and 90%).")
        lines.append("")
    lines += ["| Rate | Date | Actual (%) | Actual vs IORB (bp) | Forecast median (bp) | Forecast 5th-95th (bp) | Percentile landed |",
              "|---|---|---|---|---|---|---|"]
    for _, r in table.iterrows():
        act = "" if np.isnan(r["actual_pct"]) else f"{r['actual_pct']:.2f}"
        bp = "" if np.isnan(r["actual_bp"]) else f"{r['actual_bp']:+.0f}"
        lines.append(f"| {r['rate']} | {r['date']} | {act} | {bp} | {r['forecast_median_bp']:+.1f} | "
                     f"{r['forecast_5_95']} | {r['percentile']} |")
    (ROOT / "CALL_RESULT.md").write_text("\n".join(lines) + "\n")
    print(v)
    print(f"Wrote {ROOT / 'CALL_RESULT.md'}")


if __name__ == "__main__":
    main()
