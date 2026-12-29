"""补充：如果第一步只上电表、只用规则一，先查哪几栋的效果怎样。不选参数，也不改前面的选法。

这是看过第一次留出期结果之后才想到要算的，所以也记进 results/holdout_log.json。
"""
import json
import sys
from datetime import date

import _path  # noqa: F401
import numpy as np

from energywatch import config
from energywatch.arrays import load_panel
from energywatch.db import connect
from energywatch.holdlog import note
from energywatch.rank import draw_rounds, summarise, week_tables

out = config.RESULTS / "first_step_ranking.json"
if "--replay" not in sys.argv:
    note("补充：只看电表、只用规则一时的排先后，给分步上线用；没有改参数，也没有改选法")
con = connect(read_only=True)
panel = load_panel(con)
con.close()
first, last = panel.col(config.HOLD_START), panel.col(config.HOLD_END)
t = json.loads((config.RESULTS / "tuning.json").read_text(encoding="utf-8"))["methods"]["rule1"]
tables = week_tables(draw_rounds(panel, first, last, 500, 0.2, config.SEED_RANK + 1, only="electricity"),
                     panel, first, last, panel.col(date(2017, 7, 1)), None, "rule1", t["options"],
                     t["limits"][str(config.BUDGET)])
text = json.dumps(summarise(panel, tables, np.where(panel.meter == "electricity", 1.0, 0.0)),
                  ensure_ascii=False, indent=1) + "\n"
if "--replay" in sys.argv:
    assert out.read_text(encoding="utf-8") == text
    print("first_step_ranking.json 和存档一致")
else:
    out.write_text(text, encoding="utf-8", newline="\n")
    print(text[-700:])
