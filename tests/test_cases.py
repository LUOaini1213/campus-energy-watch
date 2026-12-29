"""查案例用的几条小查询。"""
import duckdb
import numpy as np
import pytest

from conftest import make_daily
from energywatch.db import run_sql
from energywatch.pipeline import build_alarm, build_rules

LIMITS = {"electricity": 3.0, "chilledwater": 3.0, "heat": 3.0}
P = {"building": "B", "meter": "electricity", "from": "2017-10-02", "to": "2017-10-11"}


@pytest.fixture(scope="module")
def con():
    def edit(n, m, y):
        if (n, m) == ("B", "electricity"):
            y[640:650] *= 3          # 2017-10-02 起 10 天
            y[655:658] *= 3          # 隔了几天又高了 3 天，不能和前面那段混在一起
        return y
    con = duckdb.connect()
    make_daily(con, edit)
    # 热力的夜间用量另有起伏，全天和夜间混在一起平均就看得出来
    con.execute("UPDATE daily SET kwh_night = kwh_night * (1 + 0.3 * (dayofyear(d) % 5)) WHERE meter = 'heat'")
    build_rules(con)
    build_alarm(con, LIMITS)
    con.execute("""CREATE TABLE hour_flag AS
        SELECT building_id, meter, d + INTERVAL 1 HOUR * h AS ts, kwh_day / 24 AS kwh, 'ok' AS flag
        FROM daily, range(24) t(h) WHERE building_id = 'B' AND d BETWEEN DATE '2017-09-01' AND DATE '2017-10-31'""")
    return con


def table(con, name, **p):
    cur = run_sql(con, name, **p)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def test_which_meter(con):
    r = table(con, "case/1_which_meter.sql", **P)
    assert r[0]["meter"] == "electricity" and r[0]["extra_share"] == pytest.approx(2, abs=0.3)
    assert all(abs(x["extra_share"]) < 0.2 for x in r[1:])


def test_weather_uses_only_days_before(con):
    r = {x["meter"]: x for x in table(con, "case/2_weather.sql", **P)}
    assert r["electricity"]["extra_share"] == pytest.approx(2, abs=0.2) and r["electricity"]["days"] == 10
    assert abs(r["heat"]["extra_share"]) < 0.1


def test_campus_stays_flat(con):
    r = {x["meter"]: x for x in table(con, "case/3_campus.sql", **P)}
    assert r["electricity"]["campus_times"] == pytest.approx(1, abs=0.08)
    assert r["electricity"]["this_building_times"] > 2 and r["electricity"]["holidays"] == 1   # 10-09 哥伦布日


def test_history_counts_only_the_past(con):
    r = table(con, "case/4_history.sql", **P)[0]
    assert r["past_days_as_high"] == 0 and r["past_days"] == 640


def test_first_and_last_night(con):
    r = table(con, "case/5_first_last.sql", **P)[0]
    assert (str(r["first_night"]), str(r["last_night"]), r["nights"]) == ("2017-10-02", "2017-10-11", 10)
    assert r["kwh_per_hour"] / r["usual_per_hour"] == pytest.approx(3, abs=0.5)


def test_hours_before_and_during(con):
    r = table(con, "12_case_hours.sql", **{k: v for k, v in P.items()}, before_from="2017-09-04", before_to="2017-09-30")
    assert len(r) == 48
    work = [x for x in r if not x["off_day"]]
    assert np.allclose([x["during_kwh"] - x["before_kwh"] for x in r], [x["more_kwh"] for x in r])
    assert work[0]["during_kwh"] / work[0]["before_kwh"] == pytest.approx(3, abs=0.2)


@pytest.fixture()
def small():
    """一栋楼、每天一个写死的数，方便用手数：平时 10，第 40、41 天和第 50 天到 30，第 60 天 21，第 70 天起出事（30）。"""
    con = duckdb.connect()
    con.execute("""CREATE TABLE daily AS
        SELECT 'Z' AS building_id, 'electricity' AS meter, DATE '2017-01-01' + i::INT AS d,
               CASE WHEN i IN (40, 41, 50) OR i BETWEEN 70 AND 75 THEN 30.0 WHEN i = 60 THEN 21.0 ELSE 10.0 END AS kwh_day,
               CASE WHEN i = 45 THEN NULL ELSE kwh_day / 2 END AS kwh_night
        FROM range(90) t(i)""")
    return con


def test_history_counts_times_and_longest_run(small):
    r = table(small, "case/4_history.sql", building="Z", meter="electricity", **{"from": "2017-03-12", "to": "2017-03-17"})[0]
    assert (r["level_day"], r["usual_day"], r["highest_past_night"]) == (30, 10, 15)
    assert (r["past_days"], r["past_nights"]) == (70, 69), "出事以后的日子不算过去"
    assert (r["past_days_as_high"], r["past_times"], r["longest_days"]) == (3, 2, 2)
    assert (r["past_nights_as_high"], r["past_nights_over_twice"]) == (3, 4)


def test_place_in_list():
    """三栋楼：A 一直多用 10 度没报警，B 从第 3 天起多用 5 度并报警，C 不多用。"""
    con = duckdb.connect()
    con.execute("CREATE TABLE price AS SELECT * FROM (VALUES ('electricity', 1.0), ('heat', 0.1)) t(meter, usd)")
    con.execute("""CREATE TABLE alarm AS
        SELECT b AS building_id, m AS meter, DATE '2017-10-01' + i::INT AS d, 100.0 AS expected,
               100.0 + CASE WHEN b = 'A' AND m = 'electricity' THEN 10 WHEN b = 'B' AND m = 'electricity' AND i >= 7 THEN 5
                            WHEN b = 'C' AND m = 'heat' THEN 1000 WHEN b = 'C' THEN -50 ELSE 0 END AS kwh,
               b = 'B' AND m = 'electricity' AND i = 8 AS is_alarm
        FROM (VALUES ('A'), ('B'), ('C')) x(b), (VALUES ('electricity'), ('heat')) y(m), range(20) t(i)""")
    p = {"building": "B", "from": "2017-10-08", "to": "2017-10-16"}
    e = table(con, "case/6_place_in_list.sql", meter="electricity", **p)
    assert [str(e[0]["today"]), str(e[-1]["today"]), len(e)] == ["2017-10-09", "2017-10-16", 8]
    assert (e[0]["list_order"], e[0]["alarm_first"], e[0]["buildings_alarmed"]) == (2, 1, 1)
    assert [x["alarmed"] for x in e] == [True] * 7 + [False], "只看最近 7 天报没报"
    assert e[-1]["alarm_first"] == 2
    whole = table(con, "case/6_place_in_list.sql", meter="all", **p)
    assert whole[0]["list_order"] == 3, "加上热力，C 排到前面：1000 × 0.1 × 7 比 A 的 10 × 7 多"


def test_campus_step_looks_at_whole_days_only(con):
    r = {x["meter"]: x for x in table(con, "case/3_campus.sql", **P)}
    got = con.execute("SELECT AVG(campus_times), MAX(campus_times) FROM rule2 WHERE part = 'day' AND meter = 'heat' "
                      "AND d BETWEEN DATE '2017-10-02' AND DATE '2017-10-11'").fetchone()
    assert (r["heat"]["campus_times"], r["heat"]["campus_high"]) == pytest.approx(got)


def test_days_without_a_reading_are_left_out(con):
    con.execute("CREATE OR REPLACE TEMP TABLE keep_alarm AS SELECT * FROM alarm")
    try:
        con.execute("UPDATE alarm SET kwh = NULL WHERE building_id = 'B' AND meter = 'heat' AND d BETWEEN DATE '2017-10-02' AND DATE '2017-10-06'")
        r = {x["meter"]: x for x in table(con, "case/1_which_meter.sql", **P)}
        assert abs(r["heat"]["extra_share"]) < 0.2, "没读数的天，预期也不能算进来，不然会变成少用一半"
    finally:
        con.execute("CREATE OR REPLACE TABLE alarm AS SELECT * FROM keep_alarm")


def test_hour_profile_skips_bad_hours(con):
    con.execute("CREATE OR REPLACE TEMP TABLE keep_hours AS SELECT * FROM hour_flag")
    try:
        con.execute("UPDATE hour_flag SET kwh = 1e9, flag = 'spike' WHERE ts = TIMESTAMP '2017-10-03 05:00:00'")
        r = table(con, "12_case_hours.sql", **P, before_from="2017-09-04", before_to="2017-09-30")
        assert max(x["during_kwh"] for x in r) < 1e4
    finally:
        con.execute("CREATE OR REPLACE TABLE hour_flag AS SELECT * FROM keep_hours")
