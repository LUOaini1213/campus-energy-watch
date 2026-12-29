"""测试用的小园区：6 栋楼、三种表、2016 和 2017 两年，按天生成（合成数据，种子固定）。"""
import sys
from datetime import date, timedelta
from pathlib import Path

import duckdb
import numpy as np
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from energywatch import config  # noqa: E402
from energywatch.load import make_calendar  # noqa: E402

N_DAYS = (config.DATA_END - config.DATA_START).days + 1
NAMES = ["A", "B", "C", "D", "E", "F"]


def temperature():
    t = np.arange(N_DAYS)
    return 20 - 10 * np.cos(2 * np.pi * t / 365.25) + 3 * np.sin(t * 1.7)


def make_daily(con, edit=None):
    """edit(名字, 表, 用量数组) 可以改某一条线，返回改过的。"""
    rng = np.random.default_rng(7)
    con.execute("CREATE OR REPLACE TABLE building (building_id VARCHAR, name VARCHAR, usage VARCHAR, sqm DOUBLE)")
    con.executemany("INSERT INTO building VALUES (?, ?, ?, ?)",
                    [(n, n, "教学" if i < 4 else "宿舍", 1000.0 * (i + 1)) for i, n in enumerate(NAMES)])
    make_calendar(con)
    temp = temperature()
    days = [config.DATA_START + timedelta(days=i) for i in range(N_DAYS)]
    weekend = np.array([d.isoweekday() >= 6 for d in days])
    rows = []
    for i, n in enumerate(NAMES):
        for m in config.METERS:
            size = 100.0 * (i + 1)
            y = size * np.where(weekend, 0.7, 1.0) * rng.normal(1, 0.03, N_DAYS)
            if m == "chilledwater":
                y = y * (1 + 0.05 * np.maximum(temp - 18, 0))
            if m == "heat":
                y = y * (1 + 0.05 * np.maximum(18 - temp, 0))
            if edit:
                y = edit(n, m, y.copy())
            rows += [(n, m, d, None if np.isnan(v) else float(v), None if np.isnan(v) else float(v) * 0.15)
                     for d, v in zip(days, y)]
    con.execute("CREATE OR REPLACE TEMP TABLE raw_day (building_id VARCHAR, meter VARCHAR, d DATE, kwh_day DOUBLE, kwh_night DOUBLE)")
    con.execute("CREATE OR REPLACE TEMP TABLE raw_temp (d DATE, temp_c DOUBLE)")
    _bulk(con, "raw_day", rows)
    _bulk(con, "raw_temp", list(zip(days, temp.tolist())))
    con.execute("""CREATE OR REPLACE TABLE daily AS
        SELECT building_id, meter, d, dow, is_weekend, is_holiday, temp_c, temp_c + 5 AS temp_max,
               temp_c - 5 AS temp_min, temp_c - 8 AS dew_c, 24 AS good_hours, kwh_day, kwh_night
        FROM raw_day JOIN calendar USING (d) JOIN raw_temp USING (d)""")


def _bulk(con, table, rows):
    """一行行插太慢，先写成临时 CSV 再一次读进来。"""
    import csv
    import os
    import tempfile
    fd, path = tempfile.mkstemp(suffix=".csv")
    with os.fdopen(fd, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)
    con.execute(f"INSERT INTO {table} SELECT * FROM read_csv('{Path(path).as_posix()}', header=false, all_varchar=true)")
    os.unlink(path)


@pytest.fixture(scope="session")
def campus():
    con = duckdb.connect()
    con.execute("SET threads=2; SET memory_limit='1GB'")
    make_daily(con)
    return con


@pytest.fixture()
def empty():
    con = duckdb.connect()
    con.execute("SET threads=2")
    con.execute("CREATE TABLE reading (building_id VARCHAR, meter VARCHAR, ts TIMESTAMP, kwh DOUBLE)")
    return con


def day(text):
    return date.fromisoformat(text)
