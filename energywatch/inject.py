"""插假故障：类型、大小、持续多久都写死在 config 里，这里只负责抽日子和加用量。"""
from dataclasses import dataclass

import numpy as np

from . import config


@dataclass(frozen=True)
class Case:
    row: int      # 哪块表
    kind: str
    size: float
    start: int    # 第几列开始
    days: int


def added_use(case, usual_hourly, dow):
    """每天全天多用多少、夜间多用多少（千瓦时）。usual_hourly 是开始前 28 天的小时平均。"""
    n = case.days
    x = case.size * usual_hourly
    if case.kind == "night":        # 当天 0-6 点和 22-24 点
        day, night = np.full(n, 8 * x), np.full(n, 6 * x)
    elif case.kind == "allday":
        day, night = np.full(n, 24 * x), np.full(n, 6 * x)
    elif case.kind == "drift":      # 第 1 天加 1/28，第 28 天加满，之后保持
        ramp = np.minimum(np.arange(1, n + 1) / config.FAULT_DAYS["drift"], 1)
        day, night = 24 * x * ramp, 6 * x * ramp
    elif case.kind == "weekend":
        on = (dow[case.start:case.start + n] >= 6).astype(float)
        day, night = 24 * x * on, 6 * x * on
    else:
        raise ValueError(case.kind)
    return day, night


def usual_hourly(y_day, row, start):
    return np.nanmean(y_day[row, start - 28:start]) / 24


def eligible_starts(y_day, row, days, first, last, base):
    """窗口整个落在 [first, last] 里、缺数不超过三成、这块表平时确实在用。"""
    out = []
    for s in range(first, last - days + 2):
        window, before = y_day[row, s:s + days], y_day[row, s - 28:s]
        if np.mean(np.isnan(window)) > 0.3 or np.all(np.isnan(before)):
            continue
        if np.nanmean(before) >= 0.1 * base[row] and np.nanmean(before) > 0:
            out.append(s)
    return out


def sample_cases(panel, first, last, draws, seed):
    rng = np.random.default_rng(seed)
    base = panel.base_year_mean["day"]
    cases = []
    for row in range(len(panel.building)):
        options = {n: eligible_starts(panel.use["day"], row, n, first, last, base)
                   for n in set(config.FAULT_DAYS.values())}
        for kind in config.FAULT_KINDS:
            for size in config.FAULT_SIZES:
                starts = options[config.FAULT_DAYS[kind]]
                if not starts:
                    continue
                for s in rng.choice(starts, size=min(draws, len(starts)), replace=False):
                    cases.append(Case(row, kind, size, int(s), config.FAULT_DAYS[kind]))
    return cases


def injected_use(panel, cases):
    """每个案例一行：把那块表整行抄过来，在窗口里加上假故障。"""
    rows = np.array([c.row for c in cases])
    use = {s: panel.use[s][rows].copy() for s in ("day", "night")}
    for k, c in enumerate(cases):
        day, night = added_use(c, usual_hourly(panel.use["day"], c.row, c.start), panel.dow)
        use["day"][k, c.start:c.start + c.days] += day
        use["night"][k, c.start:c.start + c.days] += night
    return rows, use
