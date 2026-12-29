"""把算出来的预期值和报警写回 data/energy.duckdb，后面的查询、网页、案例都从这里取数。

alarm          选中的算法（树），三种表都用它
alarm_stepwise 分步上线的组合：电表用规则一，冷冻水和热力用树
"""
import csv
import json
import os
import tempfile
from datetime import date

import _path  # noqa: F401
import numpy as np

from energywatch import config
from energywatch import detect as D
from energywatch.arrays import load_panel
from energywatch.db import connect
from energywatch.evaluate import SIGNALS
from energywatch.models import Boosting
from energywatch.pipeline import build_alarm, build_rules, load_limits

con = connect()
build_rules(con)
panel = load_panel(con)
pick = json.loads((config.RESULTS / "tuning.json").read_text(encoding="utf-8"))["boosting_choice"]["chosen"]
base = panel.base_year_mean
warm, last = date(2017, 7, 1), config.DATA_END
fd, tmp = tempfile.mkstemp(suffix=".csv")
with os.fdopen(fd, "w", newline="", encoding="utf-8") as fh:
    w = csv.writer(fh)
    for s in SIGNALS:
        e1 = D.same_weekday_expected(panel.use[s], 8)
        f = D.campus_factor(D.ratio_for_factor(panel.use[s], e1, base[s]), panel.meter)
        boost = Boosting(panel, pick["loss"], pick["trees"]).fit(panel.use[s], e1, f, base[s], s, warm, last)
        i, j = [v.ravel() for v in np.meshgrid(np.arange(len(panel.building)),
                                               np.arange(panel.col(warm), panel.col(last) + 1), indexing="ij")]
        pred = boost.predict(s, i, j, e1[i, j], f[i, j], base[s][i])
        w.writerows((panel.building[a], panel.meter[a], s, panel.days[b], repr(float(p)))
                    for a, b, p in zip(i, j, pred) if not np.isnan(p))
con.execute("CREATE OR REPLACE TABLE tree_expected (building_id VARCHAR, meter VARCHAR, part VARCHAR, d DATE, expected DOUBLE)")
con.execute(f"INSERT INTO tree_expected SELECT * FROM read_csv('{tmp.replace(chr(92), '/')}', header=false, all_varchar=true)")
os.unlink(tmp)

build_alarm(con, load_limits("stepwise"), "stepwise")
con.execute("CREATE OR REPLACE TABLE alarm_stepwise AS SELECT * FROM alarm")
build_alarm(con, load_limits("boosting"), "boosting")

# 对账：SQL 这边数出来的误报要和 scripts/evaluate.py 算的一样
got = con.execute("SELECT count(*) FILTER (is_alarm) / 76.0 / (122 / 7.0) FROM alarm WHERE d BETWEEN ? AND ?",
                  [config.HOLD_START, config.HOLD_END]).fetchone()[0]
want = json.loads((config.RESULTS / "holdout.json").read_text(encoding="utf-8"))["methods"]["boosting"]["carried"]["0.2"][
    "false_alarms"]["total"]
print("每栋楼每周报警日：SQL", got, "评估", want)
assert abs(got - want) < 1e-9
con.close()
