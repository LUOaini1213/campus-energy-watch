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
