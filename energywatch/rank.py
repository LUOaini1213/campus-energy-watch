"""先查哪几栋：反复抽一个星期、随机让两成楼出假故障，看每种排法的前 K 栋盖住了多少浪费。"""
import numpy as np

from . import config
from .inject import Case, added_use, usual_hourly

POLICIES = ["waste", "alarm_waste", "usage", "eui_gap", "random", "oracle"]
POLICY_CN = {"waste": "按估计浪费的钱", "alarm_waste": "先看报警的，再按估计浪费", "usage": "按总用能的钱",
             "eui_gap": "按每平方米用能高出同类多少 × 面积", "random": "随机", "oracle": "知道答案（上限）"}


def draw_rounds(panel, first, last, rounds, share, seed, only=None):
    """每一轮：一个完整的星期 + 出故障的案例。慢慢变差的从两周前开始，所以星期前后各留 14 天。"""
    rng = np.random.default_rng(seed)
    base = panel.base_year_mean["day"]
    mondays = [j for j in range(first + 14, last - 12) if panel.dow[j] == 1]
    names = sorted(set(panel.building))
    out = []
    for _ in range(rounds):
        w = int(rng.choice(mondays))
        cases = []
        for b in rng.choice(names, size=round(share * len(names)), replace=False):
            rows = [r for r in np.flatnonzero(panel.building == b) if (only is None or panel.meter[r] == only)
                    and np.nanmean(panel.use["day"][r, w - 42:w - 14]) >= 0.1 * base[r]
                    and np.isnan(panel.use["day"][r, w:w + 7]).sum() <= 2]
            if not rows:
                continue
            kind = str(rng.choice(config.FAULT_KINDS))
            start = w - 14 if kind == "drift" else w
            cases.append(Case(int(rng.choice(rows)), kind, float(rng.choice(config.FAULT_SIZES)), start,
                              config.FAULT_DAYS[kind]))
        out.append((w, cases))
    return out


def added_in_week(panel, case, w):
    """这个星期里实际多用了多少千瓦时（只算有读数的天）。"""
    day, _ = added_use(case, usual_hourly(panel.use["day"], case.row, case.start), panel.dow)
    part = day[w - case.start:w - case.start + 7]
    seen = ~np.isnan(panel.use["day"][case.row, w:w + 7])
    return float(part[seen].sum())


def score_building(values, building, names):
    return np.array([values[building == n].sum() for n in names])


def coverage(order_value, injected, k_max):
    """按 order_value 从大到小排，前 1..k_max 栋盖住了多少插入的浪费。"""
    order = np.argsort(-order_value, kind="stable")
    return np.cumsum(injected[order])[:k_max] / injected.sum()


def simulate(week_tables, building, price, eui_gap, k_max=15):
    """week_tables：每轮一份 {excess, used, alarmed, injected}（每块表一个数，千瓦时）。price：每块表的单价。"""
    names = sorted(set(building))
    curves = {p: [] for p in POLICIES}
    for t in week_tables:
        inj = score_building(t["injected"] * price, building, names)
        if inj.sum() <= 0:
            continue
        waste_m = np.maximum(t["excess"], 0) * price
        waste = score_building(waste_m, building, names)
        flagged = score_building(waste_m * t["alarmed"], building, names)
        values = {
            "waste": waste, "alarm_waste": flagged * 1e6 + waste,
            "usage": score_building(t["used"] * price, building, names),
            "eui_gap": eui_gap, "oracle": inj}
        for p, v in values.items():
            curves[p].append(coverage(v, inj, k_max))
        curves["random"].append(np.arange(1, k_max + 1) / len(names))
    return {p: np.array(c) for p, c in curves.items()}


def paired_gap(a, b, seed, times=1000):
    """两种排法覆盖之差的 95% 区间：按轮重抽。"""
    rng = np.random.default_rng(seed)
    d = a - b
    g = d[rng.integers(0, len(d), size=(times, len(d)))].mean(axis=1)
    return {"gap": float(d.mean()), "low": float(np.quantile(g, 0.025)), "high": float(np.quantile(g, 0.975))}
