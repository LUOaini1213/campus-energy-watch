"""每平方米用能、夜间底数、周末比、天气拉平后的变化。"""
import duckdb
import numpy as np
import pytest

from conftest import N_DAYS, make_daily, temperature
from energywatch import config
from energywatch.db import run_sql


def table(cur):
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def test_kwh_per_sqm_and_rank():
    con = duckdb.connect()
    make_daily(con, lambda n, m, y: np.full(N_DAYS, {"A": 10.0, "B": 40.0, "C": 30.0}.get(n, 20.0)))
    r = {(x["building_id"], x["meter"]): x for x in table(run_sql(con, "04_eui_rank.sql", year=2017))}
    a, b, c, d = (r[n, "electricity"] for n in "ABCD")      # 面积 1000、2000、3000、4000，同一类
    assert a["kwh_per_sqm"] == pytest.approx(10 * 365 / 1000)
    assert [x["peer_rank"] for x in (b, a, c, d)] == [1, 2, 2, 4]
    assert a["peers"] == 4 and r["E", "electricity"]["peers"] == 2
    assert b["times_of_peer"] == pytest.approx(2.0)         # 7.3 对中位数 3.65


def test_night_share_and_weekend_ratio(campus):
    r = {(x["building_id"], x["meter"]): x for x in table(run_sql(campus, "05_night_weekend.sql", year=2017))}
    x = r["A", "electricity"]
    assert x["night_share"] == pytest.approx(0.15 / 6 * 24)     # 夜间 6 小时用了全天的 15%
    assert x["weekend_ratio"] == pytest.approx(0.7, abs=0.02)


def test_weather_change_removes_weather_but_keeps_real_change():
    temp = temperature()
    second = np.arange(N_DAYS) >= 366

    def edit(n, m, y):
        y = 100 + 5 * np.maximum(temp + np.where(second, 0, 0) - 15, 0)
        if n == "B":
            y = np.where(second, y * 1.3, y)
        return y
    con = duckdb.connect()
    make_daily(con, edit)
    # 把 2017 年整体加热 3 度，用量也跟着涨：直接比会涨，拉平天气应该接近 0
    con.execute("UPDATE daily SET temp_c = temp_c + 3, kwh_day = kwh_day + "
                "5 * (greatest(temp_c + 3 - 15, 0) - greatest(temp_c - 15, 0)) * "
                "CASE WHEN building_id = 'B' THEN 1.3 ELSE 1 END WHERE year(d) = 2017")
    r = {(x["building_id"], x["meter"]): x for x in table(run_sql(con, "06_weather_change.sql"))}
    a, b = r["A", "electricity"], r["B", "electricity"]
    assert a["plain_change"] > 0.05 and abs(a["weather_adjusted_change"]) < 0.02
    assert b["weather_adjusted_change"] == pytest.approx(0.3, abs=0.03)
    assert a["matched_days"] > 250


def test_prices_follow_the_written_assumptions():
    assert config.USD_PER_KWH["electricity"] == 0.1066
    assert config.USD_PER_KWH["chilledwater"] == pytest.approx(0.02665)
    assert config.USD_PER_KWH["heat"] == pytest.approx(7.88 / 303.6 / 0.75)
