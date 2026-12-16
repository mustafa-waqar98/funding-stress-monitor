"""Tests for ACT/360 math and SOFR futures conventions."""
import pandas as pd
import pytest

from src.calendar.business_days import business_days
from src.turns import act360


def test_simple_interest():
    # $100mm overnight at 4.15% for one day = $11,527.78
    assert act360.simple_interest(4.15, 1) * 100e6 == pytest.approx(11527.78, abs=0.01)


def test_accrual_days_weekend_and_holiday():
    days = business_days("2026-12-28", "2027-01-08")
    acc = act360.accrual_days(days[days <= "2027-01-04"], pd.Timestamp("2027-01-05"))
    # Mon..Wed 1 day each, Thu Dec 31 applies 4 days, Mon Jan 4 applies 1
    assert list(acc) == [1, 1, 1, 4, 1]


def test_flat_path_gives_flat_rates():
    bd = business_days("2026-11-01", "2027-04-30")
    path = pd.Series(4.0, index=bd)
    assert act360.sr1_fair_value(path, 2026, 12, bd) == pytest.approx(96.0)
    # compounding a flat 4% daily for a quarter gives slightly above 4%
    sr3 = act360.sr3_fair_value(path, 2026, 12, bd)
    assert 100 - sr3 == pytest.approx(4.0, abs=0.03)
    assert 100 - sr3 > 4.0


def test_turn_moves_sr1_by_weight():
    bd = business_days("2026-11-01", "2027-04-30")
    path = pd.Series(4.0, index=bd)
    base = act360.sr1_fair_value(path, 2026, 12, bd)
    bumped = path.copy()
    bumped.loc["2026-12-31"] += 0.31  # 31bp turn premium
    moved = act360.sr1_fair_value(bumped, 2026, 12, bd)
    # Dec 31 applies only to Dec 31 inside December (Jan 1-3 belong to January):
    # weight 1/31, so the price drops by 1bp
    assert base - moved == pytest.approx(0.31 / 31, abs=1e-9)
    # In the SR3 Z6 contract (Dec 16 - Mar 17) the same fixing counts 4 days of 91
    start, end = act360.sr3_reference_period(2026, 12)
    assert (start, end) == (pd.Timestamp("2026-12-16"), pd.Timestamp("2027-03-17"))
    w = act360.turn_weight("2026-12-31", start, end, bd)
    assert w == pytest.approx(4 / 91)


def test_compounding_formula_two_days():
    r = act360.compounded_rate([4.0, 5.0], [1, 3])
    expected = ((1 + 0.04 / 360) * (1 + 0.05 * 3 / 360) - 1) * 360 / 4 * 100
    assert r == pytest.approx(expected)
