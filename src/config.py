"""Shared paths, dates and secrets loading.

Everything that touches the file system goes through the paths defined here so the
project can be cloned anywhere and run from the repo root.
"""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA_RAW = ROOT / "data" / "raw"
DATA_PROCESSED = ROOT / "data" / "processed"
DATA_MANUAL = ROOT / "data" / "manual"
OUTPUTS = ROOT / "outputs"

for _p in (DATA_RAW, DATA_PROCESSED, DATA_MANUAL, OUTPUTS):
    _p.mkdir(parents=True, exist_ok=True)

# Start of the sample. SOFR, TGCR and BGCR begin on 2018-04-02.
START_DATE = "2018-01-01"

# A polite user agent for public APIs. Deliberately generic.
USER_AGENT = "funding-stress-monitor/1.0 (research script)"


def fred_api_key():
    """Return the FRED API key from the environment or the .env file.

    The .env file may contain either a line FRED_API_KEY=xxxx or just the bare key.
    Returns None if no key is found, in which case callers fall back to FRED's
    keyless CSV download. The key is never printed or logged.
    """
    def looks_valid(k):
        # FRED keys are 32 lowercase letters and digits
        return bool(k) and len(k) == 32 and k.isalnum() and k == k.lower()

    key = (os.environ.get("FRED_API_KEY") or "").strip()
    if looks_valid(key):
        return key
    env_file = ROOT / ".env"
    if not env_file.exists():
        return None
    for line in env_file.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            name, value = line.split("=", 1)
            if name.strip() == "FRED_API_KEY":
                value = value.strip().strip("\"'")
                return value if looks_valid(value) else None
        elif looks_valid(line):
            # Bare key with no variable name.
            return line
    return None
