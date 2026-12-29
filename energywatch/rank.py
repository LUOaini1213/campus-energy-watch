"""先查哪几栋：反复抽一个星期、随机让两成楼出假故障，看每种排法的前 K 栋盖住了多少浪费。"""
from dataclasses import replace

import numpy as np

from . import config
from .evaluate import Lab
from .inject import Case, added_use, usual_hourly

# waste：规则一估计的多用量；mean4、last_week：直接拿这周减前四周的平均、减上一周；alarm_waste：先看报警的；
# usage：总用量；eui_gap：每平方米用能高出同类多少 × 面积；oracle：知道答案（上限）
POLICIES = ["waste", "mean4", "last_week", "alarm_waste", "usage", "eui_gap", "random", "oracle"]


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


def older(rounds, weeks):
    """同样的抽签，但每个故障都早开始 weeks 周：到查的那个星期，它已经坏了一阵子。"""
    return [(w, [replace(c, start=c.start - 7 * weeks, days=c.days + 7 * weeks) for c in cs]) for w, cs in rounds]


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
    """week_tables：每轮一份 {week, excess, more4, more1, used, alarmed, injected}（每块表一个数，千瓦时）。
    price：每块表的单价。返回每种排法的覆盖曲线，和每一轮抽到的是哪个星期。"""
    names = sorted(set(building))
    curves, weeks = {p: [] for p in POLICIES}, []
    for t in week_tables:
        inj = score_building(t["injected"] * price, building, names)
        if inj.sum() <= 0:
            continue
        weeks.append(t["week"])
        waste_m = np.maximum(t["excess"], 0) * price
        waste = score_building(waste_m, building, names)
        flagged = score_building(waste_m * t["alarmed"], building, names)
        values = {
            "waste": waste, "alarm_waste": flagged * 1e6 + waste,
            "mean4": score_building(np.maximum(t["more4"], 0) * price, building, names),
            "last_week": score_building(np.maximum(t["more1"], 0) * price, building, names),
            "usage": score_building(t["used"] * price, building, names),
            "eui_gap": eui_gap, "oracle": inj}
        for p, v in values.items():
            curves[p].append(coverage(v, inj, k_max))
        curves["random"].append(np.arange(1, k_max + 1) / len(names))
    return {p: np.array(c) for p, c in curves.items()}, np.array(weeks)


def paired_gap(a, b, weeks, seed, times=1000):
    """两种排法覆盖之差的 95% 区间：按星期整个重抽。

    500 轮是从同样十几个星期里反复抽的，抽到同一个星期的几轮用的是同一段真实读数，不能当成 500 份独立的证据。
    """
    rng = np.random.default_rng(seed)
    d, k = a - b, np.unique(weeks, return_inverse=True)[1]
    total, count = np.bincount(k, d), np.bincount(k)
    pick = rng.integers(0, len(count), size=(times, len(count)))
    g = total[pick].sum(1) / count[pick].sum(1)
    return {"gap": float(d.mean()), "low": float(np.quantile(g, 0.025)), "high": float(np.quantile(g, 0.975))}


def more_than_before(y, weeks):
    """这一天比前面 weeks 周同一个星期几的平均多多少。一个星期加起来，就是「这周减前几周的平均」。"""
    past = np.full((weeks,) + y.shape, np.nan)
    for k in range(1, weeks + 1):
        past[k - 1, :, 7 * k:] = y[:, :-7 * k]
    n = np.sum(~np.isnan(past), axis=0)
    return y - np.where(n > 0, np.nansum(past, axis=0) / np.maximum(n, 1), np.nan)


def week_tables(rounds, panel, first, last, warm, boosting, method, options, limits):
    """每一轮每块表六个数：三种办法估计的多用、总用量、报没报警、真正插进去的浪费。没出故障的表用真实数据。"""
    line = np.array([limits[m] for m in panel.meter])
    flat = [c for _, cs in rounds for c in cs]
    week = [w for w, cs in rounds for _ in cs]
    faulty, clean = [], None
    for i in range(0, len(flat), 1000):
        part = flat[i:i + 1000]
        lab = Lab(panel, first, last, part, warm, boosting=boosting, methods=[method])
        if clean is None:
            e = lab._expected(lab.clean, method, options, "day")
            y = panel.use["day"]
            clean = [np.nan_to_num(v) for v in (y - e, more_than_before(y, 4), more_than_before(y, 1), y)]
            rang = lab.scores(method, options) > line[:, None]
        e, z = lab._expected(lab.dirty, method, options, "day"), lab.scores(method, options, injected=True)
        y = lab.inj["day"]
        dirty = (y - e, more_than_before(y, 4), more_than_before(y, 1), y)
        for k, c in enumerate(part):
            w = slice(week[i + k], week[i + k] + 7)
            faulty.append((*(np.nansum(v[k, w]) for v in dirty), float((z[k, w] > line[c.row]).any()),
                           added_in_week(panel, c, w.start)))
    out, at = [], 0
    for w, cs in rounds:
        names = ("excess", "more4", "more1", "used", "alarmed", "injected")
        t = dict(zip(names, [v[:, w:w + 7].sum(1) for v in clean] +
                     [rang[:, w:w + 7].any(1).astype(float), np.zeros(len(panel.meter))]))
        for c in cs:
            for name, v in zip(names, faulty[at]):
                t[name][c.row] = v
            at += 1
        t["week"] = w
        out.append(t)
    return out


def summarise(panel, tables, price):
    """price：每块表的单价。返回前 1 到 15 栋的覆盖曲线、前 5 栋的覆盖、和按总用能排的差。"""
    per_sqm = panel.base_year_mean["day"] / panel.sqm
    above = np.zeros(len(panel.meter))
    for u in set(panel.usage):
        for m in config.METERS:
            pick = (panel.usage == u) & (panel.meter == m)
            if pick.any():
                above[pick] = np.maximum(per_sqm[pick] - np.median(per_sqm[pick]), 0) * panel.sqm[pick]
    eui_gap = score_building(above * price, panel.building, sorted(set(panel.building)))
    c, weeks = simulate(tables, panel.building, price, eui_gap)
    return {"rounds": len(weeks), "weeks": len(set(weeks.tolist())), "curve": {p: [round(float(v), 4) for v in c[p].mean(0)] for p in POLICIES},
            "at5": {p: float(c[p][:, 4].mean()) for p in POLICIES},
            **{f"waste_minus_{p}": paired_gap(c["waste"][:, 4], c[p][:, 4], weeks, config.SEED_BOOT)
               for p in ("usage", "mean4", "last_week", "alarm_waste")}}
