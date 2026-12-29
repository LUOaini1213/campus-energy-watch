"""在一段时间上把四种算法、选法、排先后全跑一遍。

    python scripts/evaluate.py --period tune        # 演练，结果写 data/dryrun_*，不进仓
    python scripts/evaluate.py --period holdout --why "第一次"   # 留出期，每跑一次记一笔
    python scripts/evaluate.py --period holdout --replay         # 重算一遍，核对和存档一样
"""
import argparse
import csv
import json
import time
from datetime import date

import _path  # noqa: F401
import numpy as np

from energywatch import config
from energywatch import detect as D
from energywatch.arrays import load_panel
from energywatch.db import connect
from energywatch.evaluate import METHODS, SIGNALS, Lab, bootstrap_gap, choose, recall_table, simple_mix
from energywatch.holdlog import add_result, note
from energywatch.inject import sample_cases
from energywatch.models import Boosting
from energywatch.rank import draw_rounds, older, summarise, week_tables

ap = argparse.ArgumentParser()
ap.add_argument("--period", choices=["tune", "holdout"], required=True)
ap.add_argument("--why", default="")
ap.add_argument("--replay", action="store_true")
args = ap.parse_args()
hold = args.period == "holdout"
if hold:
    assert args.why or args.replay, "跑留出期要写原因"
    first_day, last_day, seed, draws = config.HOLD_START, config.HOLD_END, config.SEED_HOLD, 2
    warm_day, out_dir, prefix = date(2017, 7, 1), config.RESULTS, "holdout"
    if args.replay:   # 重算核对：写到 data/，和 results/ 里存的一个字一个字比，不算又看了一次
        out_dir = config.ROOT / "data"
    else:
        note(args.why)
else:
    first_day, last_day, seed, draws = config.TUNE_START, config.TUNE_END, 777, 1
    warm_day, out_dir, prefix = date(2017, 1, 1), config.ROOT / "data", "dryrun"

t0 = time.time()


def say(*a):
    print(*a, f"[{time.time() - t0:.0f}s]", flush=True)


def save(name, obj):
    (out_dir / f"{prefix}{name}.json").write_text(json.dumps(obj, ensure_ascii=False, indent=1) + "\n",
                                                  encoding="utf-8", newline="\n")


tuning = json.loads((config.RESULTS / "tuning.json").read_text(encoding="utf-8"))
con = connect(read_only=True)
panel = load_panel(con, until=last_day)
con.close()
first, last, warm = panel.col(first_day), panel.col(last_day), panel.col(warm_day)
base = panel.base_year_mean

# 梯度提升树：每月初重训
pick = tuning["boosting_choice"]["chosen"]
boost = Boosting(panel, pick["loss"], pick["trees"])
for s in SIGNALS:
    e1 = D.same_weekday_expected(panel.use[s], 8)
    f = D.campus_factor(D.ratio_for_factor(panel.use[s], e1, base[s]), panel.meter)
    boost.fit(panel.use[s], e1, f, base[s], s, warm_day, last_day)
say("树训练好")


# 四种算法各自选中的设置，再加两样对照：最省事的「多百分之几就报」，和树没选上的另一个窗口
runs = {m: (m, tuning["methods"][m]["options"], tuning["methods"][m]["limits"]) for m in METHODS}
runs["percent"] = ("percent", tuning["methods"]["rule1"]["options"], {})
for t in tuning["methods"]["boosting"]["tried"]:
    o = t["options"]
    if o["smooth"] == 1 and o["hold"] == 2 and o != tuning["methods"]["boosting"]["options"]:
        runs[f"boosting_{o['width']}"] = ("boosting", o, {str(config.BUDGET): t["limits"]})


def run_cases(cases):
    """分批跑案例，返回 {(名字, 报警线名): 每个案例第几天查到}，以及没插故障时的误报。"""
    found, alarms = {}, {}
    for i in range(0, len(cases), 1000):
        lab = Lab(panel, first, last, cases[i:i + 1000], warm, boosting=boost)
        for name, (m, opt, tuned) in runs.items():
            clean, dirty = lab.scores(m, opt), lab.scores(m, opt, injected=True)
            lines = {f"equal_{q}": lab.thresholds(clean, q) for q in [config.BUDGET] + config.BUDGETS_ALSO}   # 公平比较：在这段时间上调到正好
            lines.update({f"carried_{q}": v for q, v in tuned.items()})                                       # 实际使用：调参期定下的线
            for line, limits in lines.items():
                found.setdefault((name, line), []).append(lab.detect(clean, dirty, limits))
                alarms[name, line] = {"limits": limits, **lab.false_alarms(clean, limits)}
        say("案例", min(i + 1000, len(cases)), "/", len(cases))
    return {k: np.concatenate(v) for k, v in found.items()}, alarms


cases = sample_cases(panel, first, last, draws, seed)
found, alarms = run_cases(cases)
main, used = f"equal_{config.BUDGET}", f"carried_{config.BUDGET}"
gaps = {(a, b): bootstrap_gap(panel, cases, found[a, main], found[b, main], config.SEED_BOOT)
        for i, b in enumerate(METHODS) for a in METHODS[i + 1:]}
chosen, steps = choose(gaps, {m: alarms[m, used]["total"] for m in METHODS})
meter = panel.meter[[c.row for c in cases]]
mix = simple_mix(tuning)
found["mix", main], found["mix", used] = (np.select([meter == k for k in mix], [found[m, n] for m in mix.values()]) for n in (main, used))


def short(name):
    """补充对照只留几个主要的数。"""
    out = {"recall": recall_table(panel, cases, found[name, main])["all"]["recall"],
           "by_meter": {k: v["recall"] for k, v in recall_table(panel, cases, found[name, main])["by_meter"].items()}}
    if (name, used) in alarms:
        out["false_alarms"] = {k: alarms[name, used][k] for k in ("total", *config.METERS)}
    return out


also = {name: short(name) for name in runs if name not in METHODS}
also["mix"] = {"picked": mix, **short("mix"),
               "false_alarms": {k: alarms[m, used][k] for k, m in mix.items()},
               "boosting_minus_mix": bootstrap_gap(panel, cases, found["boosting", main], found["mix", main], config.SEED_BOOT)}
also["mix"]["false_alarms"]["total"] = sum(also["mix"]["false_alarms"].values())
one_month = np.array([panel.days[c.start].month == panel.days[c.start + c.days - 1].month for c in cases])
result = {
    "period": [str(first_day), str(last_day)], "cases": len(cases), "chosen": chosen, "steps": steps,
    "methods": {m: {
        "options": tuning["methods"][m]["options"],
        "equal": {str(q): {"false_alarms": alarms[m, f"equal_{q}"],
                           "recall": recall_table(panel, cases, found[m, f"equal_{q}"])}
                  for q in [config.BUDGET] + config.BUDGETS_ALSO},
        "carried": {str(q): {"false_alarms": alarms[m, f"carried_{q}"],
                             "recall": recall_table(panel, cases, found[m, f"carried_{q}"])}
                    for q in [config.BUDGET] + config.BUDGETS_ALSO},
        "recall_when_window_in_one_month": float((found[m, main][one_month] > 0).mean()),
    } for m in METHODS},
    "cases_in_one_month": int(one_month.sum()), "also": also,
}
save("", result)
if hold and not args.replay:
    add_result({"chosen": chosen, "recall": {m: round(float((found[m, main] > 0).mean()), 4) for m in METHODS}})
with open(out_dir / f"{prefix}_cases.csv", "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh, lineterminator="\n")
    w.writerow(["building_id", "meter", "kind", "size", "start", "days"] +
               [f"{m}_{n}" for m in METHODS for n in ("equal", "carried")])
    for k, c in enumerate(cases):
        w.writerow([panel.building[c.row], panel.meter[c.row], c.kind, c.size, panel.days[c.start], c.days] +
                   [int(found[m, n][k]) for m in METHODS for n in (main, used)])
say("选中", chosen)

# 先查哪几栋：只用选中的算法
price = np.array([config.USD_PER_KWH[m] for m in panel.meter])
rank_seed = config.SEED_RANK if hold else 888
setup = dict(panel=panel, first=first, last=last, warm=warm, boosting=boost, method=chosen,
             options=tuning["methods"][chosen]["options"], limits=tuning["methods"][chosen]["limits"][str(config.BUDGET)])
tables = week_tables(draw_rounds(panel, first, last, 500, 0.2, rank_seed), **setup)
elec_rounds = draw_rounds(panel, first, last, 500, 0.2, rank_seed + 1, only="electricity")
kwh = np.where(panel.meter == "electricity", 1.0, 0.0)
elec = week_tables(elec_rounds, **setup)
is_cool, is_heat = panel.meter == "chilledwater", panel.meter == "heat"
ranking = {
    "faulty_buildings": round(0.2 * len(set(panel.building))), "usd_per_kwh": config.USD_PER_KWH,
    "money": summarise(panel, tables, price),
    "electricity_only": summarise(panel, elec, kwh),
    # 上面都是故障刚开始的那个星期。同样的抽签，换成已经坏了 1 到 6 周才来查
    "electricity_already_weeks": {str(k): summarise(panel, week_tables(older(elec_rounds, k), **setup), kwh)["at5"]
                                  for k in range(1, 7)},
    "price_checks": {
        "冷价减半": summarise(panel, tables, np.where(is_cool, price * 0.5, price)),
        "冷价加倍": summarise(panel, tables, np.where(is_cool, price * 2, price)),
        "冷的读数其实大了 3.517 倍": summarise(panel, tables, np.where(is_cool, price / 3.51685, price)),
        "热价减半": summarise(panel, tables, np.where(is_heat, price * 0.5, price)),
        "热价加倍": summarise(panel, tables, np.where(is_heat, price * 2, price)),
    },
}
save("_ranking", ranking)
say("完成")
if args.replay:
    for name in ("holdout.json", "holdout_cases.csv", "holdout_ranking.json"):
        same = (config.RESULTS / name).read_bytes() == (out_dir / name).read_bytes()
        print(name, "和存档一致" if same else "和存档不一样")
        assert same
