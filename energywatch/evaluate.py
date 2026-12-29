"""四种算法放在一起：算预期、算分数、定报警线、看查全。"""
import numpy as np

from . import config
from . import detect as D
from .inject import injected_use
from .models import Boosting, regression_expected

METHODS = ["rule1", "rule2", "regression", "boosting"]
METHOD_CN = {"rule1": "规则一：同星期中位数", "rule2": "规则二：再看全园", "regression": "线性回归",
             "boosting": "梯度提升树"}
ALARM_STYLES = [dict(smooth=1, hold=1), dict(smooth=3, hold=1), dict(smooth=1, hold=2), dict(smooth=1, hold=3)]
OPTIONS = {m: [dict(**w, width=d, **a) for w in weeks for d in (28, 56) for a in ALARM_STYLES]
           for m, weeks in (("rule1", [dict(weeks=4), dict(weeks=8)]), ("rule2", [dict(weeks=4), dict(weeks=8)]),
                            ("regression", [{}]), ("boosting", [{}]))}
SIGNALS = ("day", "night")


class Lab:
    """一段时间上的实验台。first、last 是列号（含两头）。模型只训练一次，反复用。"""

    def __init__(self, panel, first, last, cases, warm_first, boosting=None, methods=METHODS):
        self.p, self.first, self.last, self.cases = panel, first, last, cases
        self.base = panel.base_year_mean
        self.rows, self.inj = injected_use(panel, cases)
        self.group = panel.meter
        d0, d1 = panel.days[warm_first], panel.days[last]
        self.warm_first = warm_first
        self.clean, self.dirty = {}, {}      # 预期值：真实数据的、插了假故障的
        for weeks in (4, 8):
            self._rules(weeks)
        if "regression" in methods:
            for s in SIGNALS:
                e = regression_expected(panel, panel.use[s], d0, d1)
                self.clean["regression", s], self.dirty["regression", s] = e, e[self.rows]
        if "boosting" in methods:
            self._boost(boosting, d0, d1)

    def _rules(self, weeks):
        for s in SIGNALS:
            y, base = self.p.use[s], self.base[s]
            e1 = D.same_weekday_expected(y, weeks)
            ratio = D.ratio_for_factor(y, e1, base)
            factor = D.campus_factor(ratio, self.group)
            self.clean["rule1", weeks, s] = e1
            self.clean["rule2", weeks, s] = e1 * factor
            self.clean["factor", weeks, s] = factor
            y2 = self.inj[s]
            e2 = D.same_weekday_expected(y2, weeks)
            ratio2 = D.ratio_for_factor(y2, e2, base[self.rows])
            f2 = factor[self.rows].copy()
            for k, c in enumerate(self.cases):   # 自己变了，全园的中位数也会跟着动一点
                w = slice(c.start, c.start + c.days)
                peers = (self.group == self.group[c.row]) & (np.arange(len(self.group)) != c.row)
                f2[k, w] = D.nanmedian(np.vstack([ratio[peers][:, w], ratio2[k, w]]).T)
            f2 = np.where(np.isnan(f2), 1.0, f2)
            self.dirty["rule1", weeks, s] = e2
            self.dirty["rule2", weeks, s] = e2 * f2
            self.dirty["factor", weeks, s] = f2

    def _boost(self, given, d0, d1):
        p = self.p
        self.boost = given or Boosting(p)
        for s in SIGNALS:
            e1, f = self.clean["rule1", 8, s], self.clean["factor", 8, s]
            if not given:
                self.boost.fit(p.use[s], e1, f, self.base[s], s, d0, d1)
            for store, rule, fac, idx in ((self.clean, e1, f, np.arange(len(p.building))),
                                          (self.dirty, self.dirty["rule1", 8, s], self.dirty["factor", 8, s],
                                           self.rows)):
                out = np.full(rule.shape, np.nan)
                i, j = np.meshgrid(np.arange(len(idx)), np.arange(self.warm_first, self.last + 1), indexing="ij")
                i, j = i.ravel(), j.ravel()
                out[i, j] = self.boost.predict(s, idx[i], j, rule[i, j], fac[i, j], self.base[s][idx[i]])
                store["boosting", s] = out

    def _expected(self, store, method, opt, s):
        return store[(method, opt["weeks"], s) if "weeks" in opt else (method, s)]

    def scores(self, method, opt, injected=False):
        store = self.dirty if injected else self.clean
        use = self.inj if injected else self.p.use
        parts = []
        for s in SIGNALS:
            base = self.base[s][self.rows] if injected else self.base[s]
            if method == "percent":   # 最省事的对照：比规则一的预期多了百分之几，不管这块表平时波动大不大
                e = self._expected(store, "rule1", opt, s)
                parts.append((use[s] - e) / np.fmax(e, config.SMALL_EXPECTED * base[:, None]))
                continue
            parts.append(D.anomaly_score(use[s], self._expected(store, method, opt, s), base,
                                         opt["width"], opt["smooth"], self.first - opt["hold"] + 1))
        score = D.persist(D.combine(*parts), opt["hold"])[:, : self.last + 1]
        score[:, : self.first] = np.nan
        return score

    def thresholds(self, score, budget):
        return {m: D.threshold(score[self.group == m, self.first:], D.quota(budget)) for m in config.METERS}

    def line(self, limits, rows):
        return np.array([limits[m] for m in self.group[rows]])[:, None]

    def false_alarms(self, score, limits):
        """每栋楼每周几个报警日。没插故障的日子里报的都算。"""
        a = score[:, self.first:] > self.line(limits, np.arange(len(self.group)))
        weeks = a.shape[1] / 7
        n_buildings = len(set(self.p.building))
        out = {m: float(a[self.group == m].sum() / n_buildings / weeks) for m in config.METERS}
        out["total"] = float(a.sum() / n_buildings / weeks)
        by_building = np.stack([a[self.p.building == b].any(axis=0) for b in sorted(set(self.p.building))])
        out["building_days"] = float(by_building.sum() / n_buildings / weeks)
        return out

    def detect(self, clean_score, dirty_score, limits):
        """每个案例第几天查到，查不到是 0。只认「插了才响」的日子。"""
        line = self.line(limits, self.rows)
        new = (dirty_score > line) & ~(clean_score[self.rows] > line)
        out = np.zeros(len(self.cases), dtype=int)
        for k, c in enumerate(self.cases):
            hit = np.flatnonzero(new[k, c.start:c.start + c.days])
            out[k] = hit[0] + 1 if len(hit) else 0
        return out


def recall_table(panel, cases, day_found):
    """查全和几天查到，按类型、大小、表种分开。"""
    kind = np.array([c.kind for c in cases])
    size = np.array([c.size for c in cases])
    meter = panel.meter[[c.row for c in cases]]
    hit = day_found > 0

    def one(pick):
        n = int(pick.sum())
        return {"cases": n, "found": int(hit[pick].sum()), "recall": float(hit[pick].mean()) if n else None,
                "median_days": float(np.median(day_found[pick & hit])) if (pick & hit).any() else None}
    return {
        "all": one(np.ones(len(hit), bool)),
        "by_size": {f"{s:.0%}": one(size == s) for s in config.FAULT_SIZES},
        "by_kind": {k: one(kind == k) for k in config.FAULT_KINDS},
        "by_meter": {m: one(meter == m) for m in config.METERS},
        "by_kind_size": {k: {f"{s:.0%}": one((kind == k) & (size == s)) for s in config.FAULT_SIZES}
                         for k in config.FAULT_KINDS},
        "by_meter_size": {m: {f"{s:.0%}": one((meter == m) & (size == s)) for s in config.FAULT_SIZES}
                          for m in config.METERS},
    }


def gap_interval(building, week, diff, seed, times=1000):
    """查全之差的 95% 区间，两种：

    low、high：只按楼整栋重抽（设计稿事先定的，选算法用这个）。
    wide_low、wide_high：楼和开始的那一周两边一起重抽。同一周开始的假故障碰上的是同一段天气，也不是互相独立的。
    """
    rng = np.random.default_rng(seed)
    b, w = (np.unique(x, return_inverse=True)[1] for x in (building, week))
    total, count = np.zeros((b.max() + 1, w.max() + 1)), np.zeros((b.max() + 1, w.max() + 1))
    np.add.at(total, (b, w), diff)
    np.add.at(count, (b, w), 1)
    pick = rng.integers(0, len(total), size=(times, len(total)))
    gaps = total.sum(1)[pick].sum(1) / count.sum(1)[pick].sum(1)
    wide = []
    for _ in range(6 * times):   # 两边一起抽，跳动更大，次数要多
        i, j = (np.bincount(rng.integers(0, n, n), minlength=n) for n in total.shape)
        wide.append((i @ total @ j) / (i @ count @ j))
    return {"gap": float(np.mean(diff)), "low": float(np.quantile(gaps, 0.025)), "high": float(np.quantile(gaps, 0.975)),
            "wide_low": float(np.quantile(wide, 0.025)), "wide_high": float(np.quantile(wide, 0.975))}


def bootstrap_gap(panel, cases, found_a, found_b, seed, times=1000):
    """a 减 b。"""
    return gap_interval(panel.building[[c.row for c in cases]], [c.start // 7 for c in cases],
                        (found_a > 0).astype(float) - (found_b > 0).astype(float), seed, times)


def simple_mix(tuning):
    """每种表在调参期查全最高的那种简单算法（不算树）。"""
    return {m: max(("rule1", "rule2", "regression"),
                   key=lambda a: tuning["methods"][a]["recall"]["by_meter"][m]["recall"]) for m in config.METERS}


def choose(gaps, realised_total, order=METHODS):
    """设计稿第 7 节的选法：从最简单的往上走，够格才换。gaps[(复杂的, 当前的)] 是查全之差和区间。"""
    current, steps = order[0], []
    for m in order[1:]:
        g = gaps[m, current]
        ok = g["gap"] >= 0.05 and g["low"] > 0 and realised_total[m] <= 2 * config.BUDGET
        steps.append({"from": current, "to": m, **g, "realised_false_alarms": realised_total[m], "switch": bool(ok)})
        if ok:
            current = m
    return current, steps
