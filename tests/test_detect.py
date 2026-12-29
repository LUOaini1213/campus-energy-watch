"""规则、打分、报警线，以及 SQL 版和 Python 版一致。"""
import duckdb
import numpy as np
import pytest

from conftest import make_daily
from energywatch import config
from energywatch import detect as D
from energywatch.arrays import load_panel
from energywatch.db import run_sql
from energywatch.pipeline import build_alarm, build_rules

NAN = np.nan


def test_nanmedian_matches_numpy():
    a = np.random.default_rng(0).normal(size=(40, 9))
    a[a > 1] = NAN
    a[3] = NAN
    with pytest.warns(RuntimeWarning):
        want = np.nanmedian(a, axis=1)
    np.testing.assert_allclose(D.nanmedian(a), want)


def test_expected_is_median_of_same_weekday_and_never_today():
    y = np.arange(40, dtype=float)[None, :]
    y[0, 35] = 9999                                       # 今天的怪数不能影响今天的预期
    e = D.same_weekday_expected(y, 4)
    assert e[0, 35] == np.median([28, 21, 14, 7])
    assert np.isnan(e[0, 13]) and e[0, 14] == np.median([7, 0])   # 至少要有两周


def test_campus_factor_is_the_group_median_and_skips_tiny_expected():
    group = np.array(["electricity"] * 3 + ["heat"])
    y = np.array([[12.0], [13.0], [500.0], [50.0]])
    expected = np.array([[10.0], [10.0], [0.1], [100.0]])
    base = np.array([10.0, 10.0, 10.0, 100.0])
    r = D.ratio_for_factor(y, expected, base)
    assert np.isnan(r[2, 0])                              # 预期只有平时的 1%，不参加
    np.testing.assert_allclose(D.campus_factor(r, group)[:, 0], [1.25, 1.25, 1.25, 0.5])


def test_score_by_hand():
    """过去 4 天偏差 1、2、3、10：中位数 2.5，离它 1.5、0.5、0.5、7.5，离差中位数 1，乘 1.4826。"""
    y = np.array([[101.0, 102.0, 103.0, 110.0, 120.0]])
    e = np.full((1, 5), 100.0)
    z = D.anomaly_score(y, e, np.array([1.0]), width=4, smooth=1)
    floor = 0.03 * np.median([101, 102, 103, 110])
    assert z[0, 4] == pytest.approx((20 - 2.5) / max(1.4826, floor))
    z = D.anomaly_score(y, e, np.array([10.0]), width=4, smooth=1)
    assert z[0, 4] == pytest.approx((20 - 2.5) / max(1.4826, floor))


def test_floor_stops_tiny_changes_on_a_nearly_idle_meter():
    y = np.array([[0.0, 0.0, 0.0, 0.0, 1.0]])
    z = D.anomaly_score(y, np.zeros((1, 5)), np.array([1000.0]), width=4, smooth=1)
    assert z[0, 4] == pytest.approx(1 / 30)               # 离差下限 = 3% × 2016 年日均 1000


def test_combine_takes_the_higher_of_day_and_night():
    got = D.combine(np.array([[1.0, 5.0, 3.0, NAN]]), np.array([[4.0, 2.0, NAN, 9.0]]))
    np.testing.assert_allclose(got, [[4, 5, 3, NAN]])     # 夜间没数就只看全天；全天没数就不打分


def test_persist_takes_the_lower_of_two_days():
    s = np.array([[1.0, 5.0, 4.0, NAN, 9.0, 8.0]])
    np.testing.assert_allclose(D.persist(s, 2), [[NAN, 1, 4, NAN, NAN, 8]])
    np.testing.assert_allclose(D.persist(s, 1), s)


def test_threshold_leaves_exactly_the_quota():
    s = np.random.default_rng(1).normal(size=1000)
    line = D.threshold(s, 0.05)
    assert (s > line).sum() == 50
    assert D.quota(0.2) == pytest.approx(0.2 / 21)


def test_future_does_not_change_the_past(campus):
    p = load_panel(campus, until=config.TUNE_END)
    y = p.use["day"]
    cut = 500
    y2 = y.copy()
    y2[:, cut:] *= 3
    base = p.base_year_mean["day"]

    def score(v):
        e = D.same_weekday_expected(v, 4)
        e = e * D.campus_factor(D.ratio_for_factor(v, e, base), p.meter)
        return D.anomaly_score(v, e, base, 28, 1)
    np.testing.assert_allclose(score(y)[:, :cut], score(y2)[:, :cut])


def test_panel_stops_at_until(campus):
    p = load_panel(campus, until=config.TUNE_END)
    assert p.days[-1] == config.TUNE_END and p.use["day"].shape[1] == len(p.days)


LIMITS = {"electricity": 3.0, "chilledwater": 3.0, "heat": 3.0}


@pytest.fixture(scope="module")
def with_fault():
    """B 楼的电从 2017-10-02 起连着 10 天多用四成；C 楼只有一天多用；还缺了几天。"""
    def edit(n, m, y):
        if (n, m) == ("B", "electricity"):
            y[640:650] *= 1.4
            y[655] = np.nan
        if (n, m) == ("C", "electricity"):
            y[640] *= 1.8
        if (n, m) == ("D", "heat"):
            y[300:330] = np.nan
        return y
    con = duckdb.connect()
    make_daily(con, edit)
    # 夜间不能总是全天的固定比例，不然全天和夜间两个分数一样，取大取小看不出差别
    con.execute("UPDATE daily SET kwh_night = kwh_night * (1 + 0.05 * sin(dayofyear(d) * 2.3))")
    build_rules(con)
    build_alarm(con, LIMITS)
    return con


@pytest.mark.parametrize("source", ["rule2", "rule1"])
def test_sql_and_python_agree(with_fault, source):
    """rule1 放在后面跑，跑完留在库里的就是现在用的规则一。"""
    build_alarm(with_fault, LIMITS, source)
    p = load_panel(with_fault)
    parts = []
    base = p.base_year_mean
    for s in ("day", "night"):
        e = D.same_weekday_expected(p.use[s], 4)
        if source == "rule2":
            e = e * D.campus_factor(D.ratio_for_factor(p.use[s], e, base[s]), p.meter)
        parts.append(D.anomaly_score(p.use[s], e, base[s], 28, 1))
    want = D.persist(D.combine(*parts), 2)
    got = np.full(want.shape, NAN)
    row = {k: i for i, k in enumerate(zip(p.building, p.meter))}
    for b, m, d, v in with_fault.execute("SELECT building_id, meter, d, score2 FROM alarm").fetchall():
        if v is not None:
            got[row[b, m], p.col(d)] = v
    assert np.array_equal(np.isnan(got), np.isnan(want))
    np.testing.assert_allclose(got, want, atol=1e-9)


def test_two_day_rule_finds_the_long_fault_and_ignores_one_day(with_fault):
    q = "SELECT d FROM alarm WHERE building_id = ? AND meter = 'electricity' AND is_alarm AND d BETWEEN '2017-10-01' AND '2017-10-15' ORDER BY d"
    b = [r[0].isoformat() for r in with_fault.execute(q, ["B"]).fetchall()]
    assert b and b[0] == "2017-10-03", "第二天才报"
    assert with_fault.execute(q, ["C"]).fetchall() == []


def test_events_merge_short_gaps(with_fault):
    with_fault.execute("CREATE TEMP TABLE keep_alarm AS SELECT * FROM alarm")
    try:
        with_fault.execute("UPDATE alarm SET is_alarm = FALSE")
        for d in ("2017-11-01", "2017-11-02", "2017-11-05", "2017-11-09"):
            with_fault.execute("UPDATE alarm SET is_alarm = TRUE WHERE building_id = 'A' AND meter = 'heat' AND d = ?::DATE", [d])
        cur = run_sql(with_fault, "10_alarm_events.sql", first=config.HOLD_START, last=config.HOLD_END)
        rows = sorted((str(r[2]), str(r[3]), r[4], r[5]) for r in cur.fetchall())
        # 11-02 到 11-05 中间空两天，算一件；到 11-09 空三天，另算
        assert rows == [("2017-10-31", "2017-11-05", 6, 3), ("2017-11-08", "2017-11-09", 2, 1)]
    finally:
        with_fault.execute("CREATE OR REPLACE TABLE alarm AS SELECT * FROM keep_alarm")


def test_event_extra_money(with_fault):
    cur = run_sql(with_fault, "10_alarm_events.sql", first=config.HOLD_START, last=config.HOLD_END)
    names = [c[0] for c in cur.description]
    top = dict(zip(names, cur.fetchone()))
    assert (top["building_id"], top["meter"]) == ("B", "electricity")
    assert top["extra_kwh"] == pytest.approx(top["used_kwh"] - top["expected_kwh"])
    assert top["extra_usd"] == pytest.approx(top["extra_kwh"] * 0.1066)


def test_priority_puts_the_faulty_building_first(with_fault):
    cur = run_sql(with_fault, "11_priority.sql", day="2017-10-09")
    names = [c[0] for c in cur.description]
    rows = [dict(zip(names, r)) for r in cur.fetchall()]
    assert rows[0]["building_id"] == "B" and rows[0]["main_meter"] == "electricity" and rows[0]["alarmed"]
    assert rows[0]["spend_order"] > 1 and len(rows) == 6
    assert all(r["waste_usd"] >= 0 for r in rows)


def test_score_needs_two_weeks_of_history():
    """前 13 天有偏差还不打分，第 14 天开始打。SQL 和 Python 的门槛一样。"""
    con = duckdb.connect()
    con.execute("""CREATE TABLE expected_use AS SELECT 'A' AS building_id, 'heat' AS meter, 'day' AS part,
        DATE '2017-01-01' + i::INT AS d, 100.0 + i % 3 AS kwh, 100.0 AS mean_2016, 100.0 AS expected FROM range(20) t(i)""")
    con.execute("CREATE TABLE alarm_line AS SELECT 'heat' AS meter, 1.0 AS line")
    run_sql(con, "09_alarm.sql")
    first = con.execute("SELECT MIN(d) FROM alarm WHERE score IS NOT NULL").fetchone()[0]
    y = np.array([[100.0 + i % 3 for i in range(20)]])
    z = D.anomaly_score(y, np.full((1, 20), 100.0), np.array([100.0]), 28, 1)
    assert first.isoformat() == "2017-01-15" and np.flatnonzero(~np.isnan(z[0]))[0] == 14


def test_priority_adds_up_exactly_seven_days(with_fault):
    cur = run_sql(with_fault, "11_priority.sql", day="2017-10-09")
    names = [c[0] for c in cur.description]
    b = next(r for r in (dict(zip(names, r)) for r in cur.fetchall()) if r["building_id"] == "B")
    spend, = with_fault.execute("""SELECT SUM(kwh * usd) FROM alarm JOIN price USING (meter)
        WHERE building_id = 'B' AND d BETWEEN DATE '2017-10-03' AND DATE '2017-10-09'""").fetchone()
    assert b["spend_usd"] == pytest.approx(spend)


def test_tuning_and_held_out_periods_do_not_touch():
    assert (config.HOLD_START - config.TUNE_END).days == 1 and config.TUNE_START < config.TUNE_END < config.HOLD_START
    assert config.HOLD_END == config.DATA_END


def test_base_year_mean_uses_2016_only(campus):
    p = load_panel(campus)
    want = np.nanmean(p.use["day"][:, :366], axis=1)
    p.use["day"] = p.use["day"].copy()
    p.use["day"][:, 366:] *= 5
    np.testing.assert_allclose(p.base_year_mean["day"], want)
