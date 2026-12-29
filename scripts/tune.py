"""调参期（2017-03 至 2017-08）：选参数、定报警线，写进 results/tuning.json。不读留出期。

第 0 步先用 2017 年 1、2 月的预测误差给梯度提升树选损失函数和棵数。
"""
import json
import time
from datetime import date

import _path  # noqa: F401
import numpy as np

from energywatch import config
from energywatch.arrays import load_panel
from energywatch.db import connect
from energywatch import detect as D
from energywatch.evaluate import METHODS, OPTIONS, SIGNALS, Lab, recall_table
from energywatch.inject import sample_cases
from energywatch.models import Boosting

t0 = time.time()
con = connect(read_only=True)
panel = load_panel(con, until=config.TUNE_END)
con.close()

# 第 0 步：选树的参数
jan, feb_end = date(2017, 1, 1), date(2017, 2, 28)
a, b = panel.col(jan), panel.col(feb_end) + 1
base = panel.base_year_mean
rows = np.arange(len(panel.building))
picks = []
for loss in ("squared_error", "absolute_error"):
    for trees in (100, 200):
        errs = []
        for s in SIGNALS:
            e1 = D.same_weekday_expected(panel.use[s][:, :b], 8)
            f = D.campus_factor(D.ratio_for_factor(panel.use[s][:, :b], e1, base[s]), panel.meter)
            boost = Boosting(panel, loss, trees).fit(panel.use[s][:, :b], e1, f, base[s], s, jan, feb_end)
            i, j = [v.ravel() for v in np.meshgrid(rows, np.arange(a, b), indexing="ij")]
            pred = boost.predict(s, i, j, e1[i, j], f[i, j], base[s][i])
            errs.append(np.nanmean(np.abs(pred - panel.use[s][i, j]) / base[s][i]))
        picks.append({"loss": loss, "trees": trees, "mean_abs_error": round(float(np.mean(errs)), 5)})
        print(picks[-1], f"{time.time() - t0:.0f}s", flush=True)
best_tree = min(picks, key=lambda p: p["mean_abs_error"])

# 第 1 步：插假故障，给每种算法选参数
first, last = panel.col(config.TUNE_START), panel.col(config.TUNE_END)
cases = sample_cases(panel, first, last, draws=1, seed=config.SEED_TUNE)
print(len(cases), "个假故障", f"{time.time() - t0:.0f}s", flush=True)
# 训练树：从 1 月起每月一个，因为算离差要用到 3 月以前的偏差
boost = Boosting(panel, best_tree["loss"], best_tree["trees"])
warm = panel.col(jan)
for s in SIGNALS:
    e1 = D.same_weekday_expected(panel.use[s], 8)
    f = D.campus_factor(D.ratio_for_factor(panel.use[s], e1, base[s]), panel.meter)
    boost.fit(panel.use[s], e1, f, base[s], s, jan, config.TUNE_END)
    print("树训练好", s, f"{time.time() - t0:.0f}s", flush=True)
lab = Lab(panel, first, last, cases, warm, boosting=boost)
out = {"boosting_choice": {"tried": picks, "chosen": best_tree}, "cases": len(cases), "methods": {}}
for m in METHODS:
    tried = []
    for opt in OPTIONS[m]:
        clean, dirty = lab.scores(m, opt), lab.scores(m, opt, injected=True)
        limits = lab.thresholds(clean, config.BUDGET)
        found = lab.detect(clean, dirty, limits)
        tried.append({"options": opt, "recall": round(float((found > 0).mean()), 4), "limits": limits})
        print(m, opt, tried[-1]["recall"], f"{time.time() - t0:.0f}s", flush=True)
    best = max(tried, key=lambda r: r["recall"])["options"]
    clean, dirty = lab.scores(m, best), lab.scores(m, best, injected=True)
    limits = {str(q): lab.thresholds(clean, q) for q in [config.BUDGET] + config.BUDGETS_ALSO}
    out["methods"][m] = {
        "tried": tried, "options": best, "limits": limits,
        "false_alarms": lab.false_alarms(clean, limits[str(config.BUDGET)]),
        "recall": recall_table(panel, cases, lab.detect(clean, dirty, limits[str(config.BUDGET)])),
    }
(config.RESULTS / "tuning.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n",
                                            encoding="utf-8", newline="\n")
print("完成", f"{time.time() - t0:.0f}s")
