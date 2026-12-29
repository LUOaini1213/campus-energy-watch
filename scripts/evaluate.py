"""在一段时间上把四种算法、选法、排先后全跑一遍。

    python scripts/evaluate.py --period tune        # 演练，结果写 data/dryrun_*，不进仓
    python scripts/evaluate.py --period holdout --why "第一次"   # 留出期，每跑一次记一笔
"""
import argparse
import csv
import json
import subprocess
import time
from datetime import date, datetime

import _path  # noqa: F401
import numpy as np

from energywatch import config
from energywatch import detect as D
from energywatch.arrays import load_panel
from energywatch.db import connect
from energywatch.evaluate import METHODS, SIGNALS, Lab, bootstrap_gap, choose, recall_table
from energywatch.inject import sample_cases
from energywatch.models import Boosting
from energywatch.rank import POLICIES, added_in_week, draw_rounds, paired_gap, simulate

ap = argparse.ArgumentParser()
ap.add_argument("--period", choices=["tune", "holdout"], required=True)
ap.add_argument("--why", default="")
args = ap.parse_args()
hold = args.period == "holdout"
if hold:
    assert args.why, "跑留出期要写原因"
    first_day, last_day, seed, draws = config.HOLD_START, config.HOLD_END, config.SEED_HOLD, 2
    warm_day, out_dir, prefix = date(2017, 7, 1), config.RESULTS, "holdout"
    log = config.RESULTS / "holdout_log.json"
    runs = json.loads(log.read_text(encoding="utf-8")) if log.exists() else []
    commit = subprocess.run(["git", "rev-parse", "--short", "HEAD"], cwd=config.ROOT, capture_output=True, text=True).stdout.strip()
    runs.append({"n": len(runs) + 1, "when": datetime.now().strftime("%Y-%m-%d %H:%M"), "commit": commit, "why": args.why})
    log.write_text(json.dumps(runs, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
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


def run_cases(cases, methods, limits_of):
    """分批跑案例，返回 {(算法, 报警线名): 每个案例第几天查到}，以及没插故障时的误报。"""
    found, alarms = {}, {}
    for i in range(0, len(cases), 1000):
        lab = Lab(panel, first, last, cases[i:i + 1000], warm, boosting=boost)
        for m in methods:
            opt = tuning["methods"][m]["options"]
            clean, dirty = lab.scores(m, opt), lab.scores(m, opt, injected=True)
            for name, limits in limits_of(lab, m, clean).items():
                found.setdefault((m, name), []).append(lab.detect(clean, dirty, limits))
                alarms[m, name] = {"limits": limits, **lab.false_alarms(clean, limits)}
        say("案例", min(i + 1000, len(cases)), "/", len(cases))
    return {k: np.concatenate(v) for k, v in found.items()}, alarms


def limits_of(lab, m, clean):
    out = {}
    for q in [config.BUDGET] + config.BUDGETS_ALSO:
        out[f"equal_{q}"] = lab.thresholds(clean, q)                 # 公平比较：在这段时间上调到正好
        out[f"carried_{q}"] = tuning["methods"][m]["limits"][str(q)]  # 实际使用：调参期定下的线
    return out


cases = sample_cases(panel, first, last, draws, seed)
found, alarms = run_cases(cases, METHODS, limits_of)
main, used = f"equal_{config.BUDGET}", f"carried_{config.BUDGET}"
gaps = {(a, b): bootstrap_gap(panel, cases, found[a, main], found[b, main], config.SEED_BOOT)
        for i, b in enumerate(METHODS) for a in METHODS[i + 1:]}
chosen, steps = choose(gaps, {m: alarms[m, used]["total"] for m in METHODS})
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
    "cases_in_one_month": int(one_month.sum()),
}
save("", result)
with open(out_dir / f"{prefix}_cases.csv", "w", encoding="utf-8", newline="") as fh:
    w = csv.writer(fh, lineterminator="\n")
    w.writerow(["building_id", "meter", "kind", "size", "start", "days"] +
               [f"{m}_{n}" for m in METHODS for n in ("equal", "carried")])
    for k, c in enumerate(cases):
        w.writerow([panel.building[c.row], panel.meter[c.row], c.kind, c.size, panel.days[c.start], c.days] +
                   [int(found[m, n][k]) for m in METHODS for n in (main, used)])
say("选中", chosen)

# 先查哪几栋：只用选中的算法
opt = tuning["methods"][chosen]["options"]
line = np.array([tuning["methods"][chosen]["limits"][str(config.BUDGET)][m] for m in panel.meter])
price = np.array([config.USD_PER_KWH[m] for m in panel.meter])
eui16 = base["day"] / panel.sqm
usage_of = {}
con = connect(read_only=True)
for b, u in con.execute("SELECT building_id, usage FROM building").fetchall():
    usage_of[b] = u
con.close()
usage = np.array([usage_of[b] for b in panel.building])


def week_tables(rounds):
    out = []
    flat = [c for _, cs in rounds for c in cs]
    week = np.array([w for w, cs in rounds for _ in cs])
    ex, us, al, inj = [], [], [], []
    clean_excess = clean_used = clean_alarm = None
    for i in range(0, len(flat), 1000):
        part = flat[i:i + 1000]
        lab = Lab(panel, first, last, part, warm, boosting=boost)
        cs, ds = lab.scores(chosen, opt), lab.scores(chosen, opt, injected=True)
        e, e2 = lab._expected(lab.clean, chosen, opt, "day"), lab._expected(lab.dirty, chosen, opt, "day")
        if clean_excess is None:
            clean_excess = np.nan_to_num(panel.use["day"] - e)
            clean_used = np.nan_to_num(panel.use["day"])
            clean_alarm = cs > line[:, None]
        for k, c in enumerate(part):
            w = week[i + k]
            ex.append(np.nansum(lab.inj["day"][k, w:w + 7] - e2[k, w:w + 7]))
            us.append(np.nansum(lab.inj["day"][k, w:w + 7]))
            al.append(bool((ds[k, w:w + 7] > line[c.row]).any()))
            inj.append(added_in_week(panel, c, w))
        say("排先后", min(i + 1000, len(flat)), "/", len(flat))
    at = 0
    for w, cs in rounds:
        t = {"excess": clean_excess[:, w:w + 7].sum(1), "used": clean_used[:, w:w + 7].sum(1),
             "alarmed": clean_alarm[:, w:w + 7].any(1).astype(float), "injected": np.zeros(len(panel.meter))}
        for c in cs:
            t["excess"][c.row], t["used"][c.row] = ex[at], us[at]
            t["alarmed"][c.row], t["injected"][c.row] = float(al[at]), inj[at]
            at += 1
        out.append(t)
    return out


def summarise(tables, price):
    gap_m = np.zeros(len(panel.meter))
    for u in set(usage):
        for m in config.METERS:
            pick = (usage == u) & (panel.meter == m)
            gap_m[pick] = np.maximum(eui16[pick] - np.median(eui16[pick]), 0) * panel.sqm[pick]
    names = sorted(set(panel.building))
    eui_gap = np.array([(gap_m * price)[panel.building == n].sum() for n in names])
    c = simulate(tables, panel.building, price, eui_gap)
    return {"rounds": len(c["waste"]), "curve": {p: [round(float(v), 4) for v in c[p].mean(0)] for p in POLICIES},
            "at5": {p: float(c[p][:, 4].mean()) for p in POLICIES},
            "waste_minus_usage": paired_gap(c["waste"][:, 4], c["usage"][:, 4], config.SEED_BOOT),
            "alarm_minus_usage": paired_gap(c["alarm_waste"][:, 4], c["usage"][:, 4], config.SEED_BOOT)}


rank_seed = config.SEED_RANK if hold else 888
tables = week_tables(draw_rounds(panel, first, last, 500, 0.2, rank_seed))
elec = week_tables(draw_rounds(panel, first, last, 500, 0.2, rank_seed + 1, only="electricity"))
is_cool, is_heat = panel.meter == "chilledwater", panel.meter == "heat"
ranking = {
    "faulty_buildings": round(0.2 * len(set(panel.building))), "usd_per_kwh": config.USD_PER_KWH,
    "money": summarise(tables, price),
    "electricity_only": summarise(elec, np.where(panel.meter == "electricity", 1.0, 0.0)),
    "price_checks": {
        "冷价减半": summarise(tables, np.where(is_cool, price * 0.5, price)),
        "冷价加倍": summarise(tables, np.where(is_cool, price * 2, price)),
        "冷的读数其实大了 3.517 倍": summarise(tables, np.where(is_cool, price / 3.51685, price)),
        "热价减半": summarise(tables, np.where(is_heat, price * 0.5, price)),
        "热价加倍": summarise(tables, np.where(is_heat, price * 2, price)),
    },
}
save("_ranking", ranking)
say("完成")
