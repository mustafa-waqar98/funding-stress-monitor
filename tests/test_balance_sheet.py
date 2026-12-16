"""Tests for the Fed balance sheet identity and the TGA/reserves projection."""
import numpy as np
import pandas as pd
import pytest

from src.balance_sheet import identity, projection


def _weekly():
    idx = pd.date_range("2026-01-07", periods=4, freq="7D")
    w = pd.DataFrame({
        "total_assets_wed_bn": [6700, 6710, 6705, 6720],
        "fed_notes_wed_bn": [2450, 2452, 2455, 2457],
        "tga_wed_bn": [800, 900, 850, 950],
        "rrp_wed_bn": [330, 330, 331, 329],
        "other_deposits_wed_bn": [240, 238, 241, 240],
        "reserves_wed_bn": [3040, 2950, 2990, 2905],
    }, index=idx)
    return w


def test_identity_reconstructs_reserves():
    d = identity.decompose(_weekly())
    np.testing.assert_allclose(d["reserves_check"], d["reserves"])


def test_attribution_sums_to_reserve_change():
    d = identity.decompose(_weekly())
    a = identity.change_attribution(d, d.index[0], d.index[-1])
    assert a["sum_of_drivers"] == pytest.approx(a["reserves"])
    # TGA up 150 -> drains 150 of reserves
    assert a["tga"] == pytest.approx(-150)


def test_tga_increase_drains_reserves_one_for_one():
    dates = pd.bdate_range("2026-12-16", periods=5)
    tga_path = pd.Series([800, 850, 850, 900, 900], index=dates, dtype=float)
    r = projection.project_reserves(3000, 800, tga_path, rrp_now=0.0, rmp_per_month=0.0)
    assert list(r.values) == [3000, 2950, 2950, 2900, 2900]


def test_rrp_to_tga_shift_leaves_reserves_unchanged():
    dates = pd.bdate_range("2026-12-16", periods=2)
    tga_path = pd.Series([850, 900], index=dates, dtype=float)
    rrp_path = pd.Series([450, 400], index=dates, dtype=float)
    r = projection.project_reserves(3000, 800, tga_path, rrp_now=500, rrp_path=rrp_path, rmp_per_month=0.0)
    assert list(r.values) == [3000, 3000]


def test_rmp_adds_reserves():
    dates = pd.bdate_range("2026-12-16", periods=21)
    tga_path = pd.Series(800.0, index=dates)
    r = projection.project_reserves(3000, 800, tga_path, rmp_per_month=10.0)
    assert r.iloc[-1] == pytest.approx(3000 + 10 * 12 / 252 * 21)


def test_financing_rule_returns_tga_to_level_on_bill_days():
    dates = pd.bdate_range("2027-01-04", periods=6)
    settle = pd.DataFrame({"net_cash": 0.0, "bill_day": [0, 0, 1, 0, 0, 1]}, index=dates)
    settle.attrs["announced_until"] = pd.Timestamp("2027-01-01")
    primary = pd.Series([-20, -10, 5, 40, -5, -15], index=dates, dtype=float)
    path, adj = projection.project_tga_financed(800.0, dates, settle, primary)
    assert path.iloc[2] == pytest.approx(800.0)
    assert path.iloc[5] == pytest.approx(800.0)
    assert path.iloc[3] == pytest.approx(840.0)
