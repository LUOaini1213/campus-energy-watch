"""用选中的规则算每天的报警，写回 data/energy.duckdb。全部是 SQL，后面的查询、网页、案例都从这里取数。"""
import json

import _path  # noqa: F401
from energywatch import config
from energywatch.db import connect
from energywatch.pipeline import SOURCES, build_alarm, build_rules, load_limits

result = json.loads((config.RESULTS / "holdout.json").read_text(encoding="utf-8"))
chosen = result["chosen"]
if chosen not in SOURCES:
    raise SystemExit(f"选中的是 {chosen}，它的预期值要先由 Python 算好写进库，这里还没有接")
con = connect()
build_rules(con)
build_alarm(con, load_limits(chosen), chosen)

# 对账：SQL 这边数出来的误报要和 scripts/evaluate.py 用数组算的一样
got = con.execute("""SELECT count(*) FILTER (is_alarm) / count(DISTINCT building_id) / (count(DISTINCT d) / 7.0)
                     FROM alarm WHERE d BETWEEN ? AND ?""", [config.HOLD_START, config.HOLD_END]).fetchone()[0]
want = result["methods"][chosen]["carried"][str(config.BUDGET)]["false_alarms"]["total"]
print("每栋楼每周报警日：SQL", got, "评估", want)
assert abs(got - want) < 1e-9
con.close()
