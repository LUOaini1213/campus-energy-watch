"""把 07 到 09 三条查询按顺序跑完，得到每天的报警表。报警线来自 results/tuning.json。"""
import json

from . import config
from .db import run_sql

SOURCES = {   # 预期值用哪条规则。两条都在 rule2 表里
    "rule1": "SELECT building_id, meter, part, d, kwh, mean_2016, expected_rule1 AS expected FROM rule2",
    "rule2": "SELECT building_id, meter, part, d, kwh, mean_2016, expected FROM rule2",
}


def load_limits(method="rule1", budget=config.BUDGET):
    methods = json.loads((config.RESULTS / "tuning.json").read_text(encoding="utf-8"))["methods"]
    return methods[method]["limits"][str(budget)]


def build_rules(con):
    con.execute("CREATE OR REPLACE TABLE price (meter VARCHAR, usd DOUBLE)")
    con.executemany("INSERT INTO price VALUES (?, ?)", list(config.USD_PER_KWH.items()))
    run_sql(con, "07_same_weekday.sql")
    run_sql(con, "08_campus_adjust.sql")


def build_alarm(con, limits, source="rule1"):
    """要先跑过 build_rules。结果放在 alarm 表里。"""
    con.execute("CREATE OR REPLACE TABLE alarm_line (meter VARCHAR, line DOUBLE)")
    con.executemany("INSERT INTO alarm_line VALUES (?, ?)", list(limits.items()))
    con.execute(f"CREATE OR REPLACE VIEW expected_use AS {SOURCES[source]}")
    run_sql(con, "09_alarm.sql")
