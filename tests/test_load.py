"""读原始宽表、选站点、留合格楼。原始文件用现写的小 CSV 代替（合成数据）。"""
import csv
from datetime import date, datetime, timedelta

import duckdb
import pytest

from energywatch import config
from energywatch.db import run_sql
from energywatch.load import keep_qualified, load_site, site_report

HOURS = 10 * 24
#            电     冷     蒸汽   热水   面积
BUILDINGS = {
    "X_a_One": ("Yes", "Yes", "Yes", "Yes", 100.0),     # 蒸汽和热水都有，只用蒸汽
    "X_a_Two": ("Yes", "Yes", "", "Yes", 200.0),        # 没有蒸汽，用热水
    "X_a_Three": ("Yes", "", "Yes", "", 300.0),         # 没有冷冻水，不读
    "X_a_Four": ("Yes", "Yes", "Yes", "", 400.0),       # 电表缺 8% 的小时
    "X_a_Five": ("Yes", "Yes", "Yes", "", 0.0),         # 面积是 0
    "X_a_Six": ("Yes", "Yes", "Yes", "", 600.0),        # 电表和 One 一模一样
    "Y_a_Other": ("Yes", "Yes", "Yes", "", 700.0),      # 别的站点
}


def write(path, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        csv.writer(f).writerows(rows)


@pytest.fixture()
def raw(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "RAW", tmp_path)
    monkeypatch.setattr(config, "DATA_START", date(2017, 1, 1))
    monkeypatch.setattr(config, "DATA_END", date(2017, 1, 10))
    write(tmp_path / "metadata.csv", [["building_id", "site_id", "primaryspaceusage", "sub_primaryspaceusage", "sqm", "sqft",
                                       "yearbuilt", "electricity", "chilledwater", "steam", "hotwater"]] +
          [[b, b[0], "Office", "Office", v[4], v[4] * 10.76, "", *v[:4]] for b, v in BUILDINGS.items()])
    ts = [(datetime(2017, 1, 1) + timedelta(hours=i)).isoformat(" ") for i in range(HOURS)]
    for k, name in enumerate(("electricity", "chilledwater", "steam", "hotwater")):
        cols = [b for b, v in BUILDINGS.items() if v[k] == "Yes"]

        def value(b, i):
            if name == "electricity" and b == "X_a_Four" and i < 0.08 * HOURS:
                return ""
            who = "X_a_One" if name == "electricity" and b == "X_a_Six" else b
            return 1000 * (k + 1) + 10 * list(BUILDINGS).index(who) + i % 5
        write(tmp_path / f"{name}.csv", [["timestamp", *cols]] + [[t, *(value(b, i) for b in cols)] for i, t in enumerate(ts)])
    write(tmp_path / "weather.csv", [["timestamp", "site_id", "airTemperature", "dewTemperature"]] +
          [[t, s, 20 if s == "X" else 0, 10] for t in ts for s in "XY"])
    return duckdb.connect()


def test_load_site_keeps_three_meter_buildings_and_prefers_steam(raw):
    load_site(raw, "X")
    got = {(b, m): (n, v) for b, m, n, v in raw.execute(
        "SELECT building_id, meter, COUNT(*), MIN(kwh) FROM reading GROUP BY ALL").fetchall()}
    assert {b for b, _ in got} == {"X_a_One", "X_a_Two", "X_a_Four", "X_a_Five", "X_a_Six"}
    assert all(n == HOURS for n, _ in got.values()), "一小时一条，蒸汽和热水不能都算进来"
    assert got["X_a_One", "heat"][1] == 3000 and got["X_a_Two", "heat"][1] == 4010
    assert raw.execute("SELECT DISTINCT temp_c FROM weather_hour").fetchall() == [(20,)]


def test_site_report_counts_buildings_under_each_limit(raw):
    r = site_report(raw, "X")
    assert (r["three_meter_buildings"], r["qualified_5pct"], r["qualified_10pct"]) == (5, 4, 5)
    assert r["weather_share"] == 1 and r["duplicate_rows"] == 0


def test_keep_qualified_drops_bad_meters_no_area_and_copies(raw):
    load_site(raw, "X")
    run_sql(raw, "01_hour_flag.sql")
    health, twins = keep_qualified(raw)
    assert len(health) == 15
    assert [(t["first"], t["second"], t["meter"]) for t in twins] == [("X_a_One", "X_a_Six", "electricity")]
    for table in ("building", "reading", "hour_flag"):
        kept = {r[0] for r in raw.execute(f"SELECT DISTINCT building_id FROM {table}").fetchall()}
        assert kept == {"X_a_One", "X_a_Two"}, table
