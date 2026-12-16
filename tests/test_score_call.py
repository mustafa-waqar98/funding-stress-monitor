"""Tests for the percentile lookup used to score the year-end call."""
import numpy as np

from score_call import percentile_of

Q = np.array([-5.0, -2.0, 3.0, 10.0, 18.0, 39.0, 58.0])  # 1,5,25,50,75,95,99


def test_median_and_interpolation():
    assert percentile_of(10.0, Q)[0] == 50
    assert percentile_of(14.0, Q)[0] == 62.5   # halfway between the 50th and 75th


def test_outside_range_and_missing():
    assert percentile_of(80.0, Q)[1] == ">99"
    assert percentile_of(-9.0, Q)[1] == "<1"
    assert percentile_of(np.nan, Q)[1] == "not yet published"
