"""误报口径、查到的口径、选哪个算法的门槛、排先后。"""
import numpy as np
import pytest

from energywatch import config
from energywatch.arrays import load_panel
from energywatch import detect as D
from energywatch.evaluate import Lab, bootstrap_gap, choose, gap_interval, recall_table, simple_mix
from energywatch.inject import Case
from energywatch.models import Boosting, regression_expected
from energywatch.rank import (added_in_week, coverage, draw_rounds, more_than_before, older, paired_gap, simulate,
                              summarise, week_tables)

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


def test_alarm_after_the_window_does_not_count(lab):
    clean = np.full((18, lab.last + 1), -1.0)
    dirty = np.full((2, lab.last + 1), -1.0)
    c = lab.cases[0]
    limits = {m: 5.0 for m in config.METERS}
    dirty[0, c.start - 1] = dirty[0, c.start + c.days] = 9
    assert lab.detect(clean, dirty, limits)[0] == 0
    dirty[0, c.start + c.days - 1] = 9
    assert lab.detect(clean, dirty, limits)[0] == c.days


def test_campus_factor_with_a_fault_replaces_its_own_meter(lab):
    """插了假故障以后，全园中位数里自己那一块要换成插过的，别的不动，也不能算两遍。"""
    c, w = lab.cases[0], slice(lab.cases[0].start, lab.cases[0].start + 14)
    y, base = lab.p.use["day"], lab.base["day"]
    ratio = D.ratio_for_factor(y, D.same_weekday_expected(y, 4), base)
    mine = lab.inj["day"][:1]
    ratio[c.row] = D.ratio_for_factor(mine, D.same_weekday_expected(mine, 4), base[[c.row]])[0]
    want = np.nanmedian(ratio[lab.group == "electricity"][:, w], axis=0)
    np.testing.assert_allclose(lab.dirty["factor", 4, "day"][0, w], want)


def test_percent_rule_is_the_share_above_expected_two_days_running(lab):
    z = lab.scores("percent", OPT)
    c, j = lab.cases[0], lab.first + 30
    parts = [(lab.p.use[s] / D.same_weekday_expected(lab.p.use[s], 4) - 1)[c.row] for s in ("day", "night")]
    share = np.fmax(*parts)
    assert z[c.row, j] == pytest.approx(min(share[j], share[j - 1]))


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


def test_regression_never_trains_on_the_month_it_predicts(campus):
    p = load_panel(campus)
    a, b = p.col(config.HOLD_START), p.col(config.HOLD_START.replace(month=10))
    y = p.use["day"].copy()
    before = regression_expected(p, y, config.HOLD_START, p.days[-1])
    y[:, a:] *= 3
    after = regression_expected(p, y, config.HOLD_START, p.days[-1])
    np.testing.assert_allclose(after[:, a:b], before[:, a:b])
    assert np.nanmedian(after[:, b:] / before[:, b:]) > 1.05, "到下个月就该学到新的数了"


def test_boosting_never_trains_on_the_month_it_predicts(campus):
    p = load_panel(campus, until=config.TUNE_START.replace(day=31))
    a, base = p.col(config.TUNE_START), p.base_year_mean["day"]
    y = p.use["day"].copy()
    rule, i = np.repeat(base[:, None], y.shape[1], axis=1), np.arange(18)
    j = np.full(18, a + 6)

    def predict(v):
        m = Boosting(p, max_iter=20).fit(v, rule, np.ones_like(v), base, "day", config.TUNE_START, p.days[-1])
        return m.predict("day", i, j, rule[i, j], np.ones(18), base)
    before = predict(y)
    y[:, a:] *= 3
    np.testing.assert_allclose(predict(y), before)
    y[2, 60:90] = np.nan
    assert np.isfinite(predict(y)).all(), "训练里缺的天要跳过"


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
    assert set(same.values()) == {0.0}


def test_interval_treats_a_building_and_a_week_as_one_piece():
    b, w = (v.ravel() for v in np.meshgrid(np.arange(20), np.arange(10), indexing="ij"))
    b, w = np.repeat(b, 5), np.repeat(w, 5)                       # 1,000 个案例，20 栋楼、10 个星期
    g = gap_interval(b, w, (b < 10).astype(float), 1)             # 一半的楼全找到，另一半全没有
    assert g["gap"] == 0.5 and g["high"] - g["low"] > 0.35, "按案例抽只有 0.06 宽"
    g = gap_interval(b, w, (w < 5).astype(float), 1)              # 差别只在星期上：按楼抽看不出来
    assert g["high"] - g["low"] < 1e-9 and g["wide_high"] - g["wide_low"] > 0.4


def test_ranking_interval_counts_weeks_not_rounds():
    weeks = np.repeat([1, 2, 3, 4], 100)
    g = paired_gap(np.where(weeks <= 2, 0.6, 0.2), np.zeros(400), weeks, 1)
    assert g["gap"] == pytest.approx(0.4) and g["high"] - g["low"] > 0.3


def test_simple_mix_takes_the_best_simple_method_for_each_meter():
    got = {"rule1": (0.5, 0.1, 0.2), "rule2": (0.4, 0.3, 0.1), "regression": (0.1, 0.2, 0.3), "boosting": (0.9, 0.9, 0.9)}
    tuning = {"methods": {a: {"recall": {"by_meter": {m: {"recall": x} for m, x in zip(config.METERS, v)}}} for a, v in got.items()}}
    assert simple_mix(tuning) == {"electricity": "rule1", "chilledwater": "rule2", "heat": "regression"}


def test_more_than_before_is_this_day_minus_the_same_weekdays():
    y = np.arange(35, dtype=float)[None, :] ** 2
    y[0, 7] = np.nan
    assert more_than_before(y, 1)[0, 28] == 28 ** 2 - 21 ** 2
    assert more_than_before(y, 4)[0, 28] == pytest.approx(28 ** 2 - (21 ** 2 + 14 ** 2 + 0) / 3)
    assert np.isnan(more_than_before(y, 1)[0, 3])


def test_older_faults_start_earlier_and_keep_going(campus):
    p = load_panel(campus)
    w = next(j for j in range(p.col(config.HOLD_START) + 28, p.col(config.HOLD_END)) if p.dow[j] == 1)
    row = int(np.flatnonzero((p.building == "B") & (p.meter == "electricity"))[0])
    rounds = [(w, [Case(row, "drift", 0.4, w - 14, 28), Case(row, "allday", 0.4, w, 14)])]
    usual = np.nanmean(p.use["day"][row, w - 42:w - 14]) * 0.4
    now = [added_in_week(p, c, w) for c in rounds[0][1]]
    assert now[0] == pytest.approx(usual * np.arange(15, 22).sum() / 28), "查的是涨到一半以后的那一周"
    drift, allday = older(rounds, 3)[0][1]
    assert (drift.start, drift.days, allday.start, allday.days) == (w - 35, 49, w - 21, 35)
    usual = np.nanmean(p.use["day"][row, w - 63:w - 35]) * 0.4
    assert added_in_week(p, drift, w) == pytest.approx(usual * 7), "涨满以后保持"


def test_week_tables_and_the_effect_of_an_old_fault(campus):
    p = load_panel(campus)
    first, last = p.col(config.HOLD_START), p.col(config.HOLD_END)
    w = next(j for j in range(first + 50, last) if p.dow[j] == 1)
    row = int(np.flatnonzero((p.building == "B") & (p.meter == "electricity"))[0])
    rounds = [(w, [Case(row, "allday", 0.4, w, 14)])]
    setup = dict(panel=p, first=first, last=last, warm=p.col(config.HOLD_START.replace(month=7)), boosting=NoTree(p),
                 method="rule1", options=OPT, limits={m: 5.0 for m in config.METERS})
    new, old = (week_tables(r, **setup)[0] for r in (rounds, older(rounds, 5)))
    assert new["week"] == w and new["injected"][row] == pytest.approx(new["used"][row] / 1.4 * 0.4, rel=0.1)
    for key in ("excess", "more4", "more1"):
        assert new[key][row] == pytest.approx(new["injected"][row], rel=0.3), key
        assert abs(old[key][row]) < 0.4 * old["injected"][row], "坏了五周，参照里全是坏的日子"
    assert new["alarmed"][row] == 1 and old["alarmed"][row] == 0
    s = summarise(p, [new], np.where(p.meter == "electricity", 1.0, 0.0))
    assert s["rounds"] == s["weeks"] == 1 and s["curve"]["waste"][0] == s["curve"]["oracle"][0] == 1


def test_ranking_by_use_per_sqm_looks_at_the_part_above_the_median(campus):
    p = load_panel(campus)
    p.sqm = np.where(p.building == "C", 100.0, 1e6)       # C 每平方米用得远比同类多
    blank = {k: np.zeros(18) for k in ("excess", "more4", "more1", "used", "alarmed", "injected")}
    t = {**blank, "week": 700, "injected": ((p.building == "C") & (p.meter == "electricity")).astype(float)}
    assert summarise(p, [t], np.ones(18))["curve"]["eui_gap"][0] == 1


def test_coverage_counts_from_the_top():
    np.testing.assert_allclose(coverage(np.array([1.0, 9.0, 5.0]), np.array([10.0, 30.0, 60.0]), 3), [0.3, 0.9, 1.0])


def test_simulation_policies():
    building = np.array(["A", "B", "C", "A", "B", "C"])
    t = {"week": 1, "more4": np.array([0.0, 0, 9, -99, 0, 0]), "more1": np.array([1.0, 9, 0, 0, 0, 0]),
         "excess": np.array([5.0, 0, 1, -50, 0, 0]), "used": np.array([10.0, 100, 50, 0, 0, 0]),
         "alarmed": np.array([0.0, 0, 1, 0, 0, 0]), "injected": np.array([5.0, 0, 1, 0, 0, 0])}
    c, weeks = simulate([t], building, np.ones(6), np.array([0.0, 0.0, 1.0]), k_max=3)
    assert list(weeks) == [1]
    assert c["mean4"][0, 0] == pytest.approx(1 / 6) and c["last_week"][0, 0] == 0
    assert c["waste"][0, 0] == pytest.approx(5 / 6)          # A 的另一块表少用了 50，不拿来抵
    assert c["usage"][0, 0] == 0 and c["alarm_waste"][0, 0] == pytest.approx(1 / 6)
    assert c["random"][0, 0] == pytest.approx(1 / 3) and c["oracle"][0, 1] == 1
    assert paired_gap(c["waste"][:, 0], c["usage"][:, 0], weeks, 1)["gap"] == pytest.approx(5 / 6)


def test_rounds_use_full_weeks(campus):
    p = load_panel(campus)
    first, last = p.col(config.HOLD_START), p.col(config.HOLD_END)
    for w, cases in draw_rounds(p, first, last, 20, 0.5, 3):
        assert p.days[w].isoweekday() == 1 and len(cases) == 3
        assert all(first <= c.start and c.start + c.days - 1 <= last for c in cases)
        assert len({p.building[c.row] for c in cases}) == 3
