"""Daily update: re-download the latest data and rebuild the forecast and dashboard.

Run each morning after 9:00 ET (SOFR and EFFR are out by then):
    python3 update.py
It re-downloads all sources, reuses the last backtest (rerun it weekly with
`python3 run_all.py`), refits the live forecast and rebuilds outputs/dashboard.html.
"""
import sys

import run_all

if __name__ == "__main__":
    sys.argv = [sys.argv[0], "--refresh", "--skip-backtest"]
    run_all.main()
