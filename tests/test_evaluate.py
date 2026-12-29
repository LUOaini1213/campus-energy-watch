"""误报口径、查到的口径、选哪个算法的门槛、排先后。"""
import numpy as np
import pytest

from energywatch import config
from energywatch.arrays import load_panel
from energywatch.evaluate import Lab, bootstrap_gap, choose, recall_table
from energywatch.inject import Case
from energywatch.models import Boosting
from energywatch.rank import coverage, draw_rounds, paired_gap, simulate

OPT = dict(weeks=4, width=28, smooth=1, hold=2)


class NoTree(Boosting):
    """测试里不训练树，预期直接用规则一。"""

    def predict(self, signal, i, j, rule, factor, base):
        return rule


@pytest.fixture(scope="module")
def lab(campus):
    p = load_panel(campus)
    first, last = p.col(config.HOLD_START), p.col(config.HOLD_END)
    row = int(np.flatnonzero((p.building == "C") & (p.meter == "electricity"))[0])
    cases = [Case(row, "allday", 0.4, first + 20, 14), Case(row, "allday", 0.0, first + 20, 14)]
    return Lab(p, first, last, cases, p.col(config.HOLD_START.replace(month=7)), boosting=NoTree(p))


def test_big_fault_found_on_day_two_and_zero_fault_never(lab):
    clean, dirty = lab.scores("rule2", OPT), lab.scores("rule2", OPT, injected=True)
    limits = {m: 5.0 for m in config.METERS}
    assert list(lab.detect(clean, dirty, limits)) == [2, 0]


def test_days_that_already_rang_do_not_count(lab):
    clean, dirty = lab.scores("rule2", OPT), lab.scores("rule2", OPT, injected=True)
    c = lab.cases[0]
    clean = clean.copy()
    clean[c.row, c.start:c.start + 5] = 99
    found = lab.detect(clean, dirty, {m: 5.0 for m in config.METERS})
    assert found[0] == 6


def test_false_alarm_rate_is_per_building_per_week(lab):
    score = np.full((18, lab.last + 1), -1.0)
    score[0, lab.first:lab.first + 12] = 9
    out = lab.false_alarms(score, {m: 5.0 for m in config.METERS})
    assert out["total"] == pytest.approx(12 / 6 / (122 / 7))


def test_regression_follows_temperature(lab):
    p, e = lab.p, lab.clean["regression", "day"]
    row = int(np.flatnonzero((p.building == "A") & (p.meter == "chilledwater"))[0])
    y = p.use["day"][row, lab.first:lab.last + 1]
    gap = np.abs(e[row, lab.first:lab.last + 1] - y) / y
    assert np.nanmedian(gap) < 0.06


def test_boosting_trains_and_predicts(campus):
    p = load_panel(campus, until=config.TUNE_START.replace(day=31))
    y, base = p.use["day"], p.base_year_mean["day"]
    rule = np.repeat(base[:, None], y.shape[1], axis=1)
    b = Boosting(p, max_iter=30).fit(y, rule, np.ones_like(y), base, "day", config.TUNE_START, p.days[-1])
    assert len(b.models) == 3
    i = np.arange(18)
    j = np.full(18, p.col(config.TUNE_START) + 6)
    pred = b.predict("day", i, j, rule[i, j], np.ones(18), base)
    assert np.nanmedian(np.abs(pred / y[i, j] - 1)) < 0.15


def gap(g, low):
    return {"gap": g, "low": low, "high": g + 0.05}


def test_choose_needs_five_points_and_a_clear_interval():
    fa = dict.fromkeys(["rule1", "rule2", "regression", "boosting"], 0.2)
    order = ["rule1", "rule2", "regression", "boosting"]
    all_gaps = {(a, b): gap(0.04, 0.02) for a in order for b in order if a != b}
    assert choose(all_gaps, fa)[0] == "rule1"
    all_gaps["rule2", "rule1"] = gap(0.06, 0.03)
    assert choose(all_gaps, fa)[0] == "rule2"
    all_gaps["boosting", "rule2"] = gap(0.08, -0.01)
    assert choose(all_gaps, fa)[0] == "rule2"
    all_gaps["boosting", "rule2"] = gap(0.08, 0.01)
    assert choose(all_gaps, fa)[0] == "boosting"
    assert choose(all_gaps, {**fa, "boosting": 0.41})[0] == "rule2", "误报翻倍还多就不换"


def test_recall_table_and_bootstrap(lab):
    t = recall_table(lab.p, lab.cases, np.array([3, 0]))
    assert t["all"] == {"cases": 2, "found": 1, "recall": 0.5, "median_days": 3.0}
    same = bootstrap_gap(lab.p, lab.cases, np.array([3, 0]), np.array([2, 0]), 1)
    assert same == {"gap": 0.0, "low": 0.0, "high": 0.0}


def test_coverage_counts_from_the_top():
    np.testing.assert_allclose(coverage(np.array([1.0, 9.0, 5.0]), np.array([10.0, 30.0, 60.0]), 3), [0.3, 0.9, 1.0])


def test_simulation_policies():
    building = np.array(["A", "B", "C", "A", "B", "C"])
    t = {"excess": np.array([5.0, 0, 1, -50, 0, 0]), "used": np.array([10.0, 100, 50, 0, 0, 0]),
         "alarmed": np.array([0.0, 0, 1, 0, 0, 0]), "injected": np.array([5.0, 0, 1, 0, 0, 0])}
    c = simulate([t], building, np.ones(6), np.array([0.0, 0.0, 1.0]), k_max=3)
    assert c["waste"][0, 0] == pytest.approx(5 / 6)          # A 的另一块表少用了 50，不拿来抵
    assert c["usage"][0, 0] == 0 and c["alarm_waste"][0, 0] == pytest.approx(1 / 6)
    assert c["random"][0, 0] == pytest.approx(1 / 3) and c["oracle"][0, 1] == 1
    assert paired_gap(c["waste"][:, 0], c["usage"][:, 0], 1)["gap"] == pytest.approx(5 / 6)


def test_rounds_use_full_weeks(campus):
    p = load_panel(campus)
    first, last = p.col(config.HOLD_START), p.col(config.HOLD_END)
    for w, cases in draw_rounds(p, first, last, 20, 0.5, 3):
        assert p.days[w].isoweekday() == 1 and len(cases) == 3
        assert all(first <= c.start and c.start + c.days - 1 <= last for c in cases)
        assert len({p.building[c.row] for c in cases}) == 3
