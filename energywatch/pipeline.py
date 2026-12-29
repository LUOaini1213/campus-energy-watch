"""把 07 到 09 三条查询按顺序跑完，得到每天的报警表。报警线来自 results/tuning.json。"""
import json

from . import config
from .db import run_sql


def load_limits(method="rule2", budget=config.BUDGET):
    t = json.loads((config.RESULTS / "tuning.json").read_text(encoding="utf-8"))
    return t["methods"][method]["limits"][str(budget)]


def build_alarm(con, limits):
    con.execute("CREATE OR REPLACE TABLE alarm_line (meter VARCHAR, line DOUBLE)")
    con.executemany("INSERT INTO alarm_line VALUES (?, ?)", list(limits.items()))
    con.execute("CREATE OR REPLACE TABLE price (meter VARCHAR, usd DOUBLE)")
    con.executemany("INSERT INTO price VALUES (?, ?)", list(config.USD_PER_KWH.items()))
    for name in ("07_same_weekday.sql", "08_campus_adjust.sql", "09_alarm.sql"):
        run_sql(con, name)
