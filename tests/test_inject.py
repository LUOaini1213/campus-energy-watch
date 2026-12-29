"""假故障加了多少、抽样条件。"""
import numpy as np
import pytest

from energywatch import config
from energywatch.arrays import load_panel
from energywatch.inject import Case, added_use, eligible_starts, injected_use, sample_cases, usual_hourly

DOW = np.array([(i % 7) + 1 for i in range(100)])


def test_amounts_by_kind():
    day, night = added_use(Case(0, "night", 0.2, 0, 14), 10.0, DOW)
    assert day[0] == pytest.approx(8 * 2) and night[0] == pytest.approx(6 * 2)
    day, night = added_use(Case(0, "allday", 0.2, 0, 14), 10.0, DOW)
    assert day[5] == pytest.approx(48) and night[5] == pytest.approx(12)
    day, _ = added_use(Case(0, "drift", 0.2, 0, 28), 10.0, DOW)
    assert day[0] == pytest.approx(48 / 28) and day[27] == pytest.approx(48) and np.all(np.diff(day) > 0)
    day, _ = added_use(Case(0, "weekend", 0.2, 0, 14), 10.0, DOW)
    assert list(np.flatnonzero(day)) == [5, 6, 12, 13]


def test_usual_use_looks_only_before_the_fault():
    y = np.full((1, 60), 240.0)
    y[0, 40:] = 9999
    assert usual_hourly(y, 0, 40) == 10.0


def test_idle_meter_and_gappy_window_are_skipped():
    y = np.full((2, 100), 100.0)
    y[0, 20:50] = 5.0                       # 开始前几乎没在用
    y[1, 60:66] = np.nan
    base = np.array([100.0, 100.0])
    s0 = eligible_starts(y, 0, 14, 48, 99, base)
    assert 50 not in s0 and s0[-1] == 86    # 窗口整个落在里面
    s1 = eligible_starts(y, 1, 14, 48, 99, base)
    assert 58 not in s1 and 70 in s1        # 14 天里缺 6 天，超过三成


def test_cases_cover_everything_and_stay_inside(campus):
    p = load_panel(campus)
    first, last = p.col(config.HOLD_START), p.col(config.HOLD_END)
    a, b = (sample_cases(p, first, last, 2, 9) for _ in range(2))
    assert a == b, "种子固定，抽两次要一样"
    assert len(a) == 18 * 4 * 3 * 2
    assert all(c.start >= first and c.start + c.days - 1 <= last for c in a)
    rows, use = injected_use(p, a)
    c = a[0]
    inside = slice(c.start, c.start + c.days)
    before = use["day"][0, : c.start]
    np.testing.assert_array_equal(before, p.use["day"][c.row, : c.start])
    assert np.nansum(use["day"][0, inside] - p.use["day"][c.row, inside]) > 0
