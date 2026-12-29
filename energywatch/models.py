"""线性回归和梯度提升树的预期值。每月初用上个月底以前的数重新算一次。"""
from datetime import date

import numpy as np

COOL_BASE = HEAT_BASE = 18.0  # 摄氏度。日均气温高于它算降温度数，低于它算升温度数


def month_starts(panel, first, last):
    out, y, m = [], first.year, first.month
    while date(y, m, 1) <= last:
        out.append(date(y, m, 1))
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return out


def regression_features(panel):
    t = panel.weather["temp_c"]
    cols = [np.ones_like(t), np.maximum(t - COOL_BASE, 0), np.maximum(HEAT_BASE - t, 0), panel.holiday.astype(float)]
    cols += [(panel.dow == k).astype(float) for k in range(2, 8)]  # 周一当基准
    return np.column_stack(cols)


def regression_expected(panel, y, first, last):
    """每块表一个最小二乘。用过去最多 365 天。"""
    X = regression_features(panel)
    out = np.full(y.shape, np.nan)
    starts = month_starts(panel, first, last) + [None]
    for a, b in zip(starts, starts[1:]):
        lo = panel.col(a)
        hi = panel.col(b) if b else y.shape[1]
        train = slice(max(lo - 365, 0), lo)
        for i in range(y.shape[0]):
            ok = ~np.isnan(y[i, train])
            if ok.sum() < 180:
                continue
            Xi = X[train][ok]
            beta = np.linalg.solve(Xi.T @ Xi + 1e-3 * np.eye(X.shape[1]), Xi.T @ y[i, train][ok])
            out[i, lo:hi] = np.maximum(X[lo:hi] @ beta, 0)
    return out


FEATURES = ["气温平均", "气温最高", "气温最低", "前一天气温", "露点", "星期几", "假日", "一年第几天", "哪栋楼", "面积",
            "规则一预期", "全园共同变化"]


class Boosting:
    """每种表、每个信号（全天、夜间）、每个月一个模型。目标是 用量 ÷ 2016 年日均。"""

    def __init__(self, panel, loss="absolute_error", max_iter=200):
        self.panel, self.loss, self.max_iter = panel, loss, max_iter
        w = panel.weather
        prev = np.concatenate([w["temp_c"][:1], w["temp_c"][:-1]])
        doy = np.array([d.timetuple().tm_yday for d in panel.days], dtype=float)
        self.by_day = np.column_stack([w["temp_c"], w["temp_max"], w["temp_min"], prev, w["dew_c"],
                                       panel.dow.astype(float), panel.holiday.astype(float), doy])
        self.models = {}
        names = {b: i for i, b in enumerate(sorted(set(panel.building)))}
        self.code = np.array([names[b] for b in panel.building], dtype=float)

    def rows(self, i, j, rule, factor):
        """第 i 块表第 j 天的特征；rule 已经除过 2016 年日均。"""
        return np.column_stack([self.by_day[j], self.code[i], self.panel.sqm[i], rule, factor])

    def fit(self, y, rule, factor, base, signal, first, last, warm=56):
        from sklearn.ensemble import HistGradientBoostingRegressor
        for m in np.unique(self.panel.meter):
            rows_m = np.flatnonzero(self.panel.meter == m)
            for a in month_starts(self.panel, first, last):
                i, j = np.meshgrid(rows_m, np.arange(warm, self.panel.col(a)), indexing="ij")
                i, j = i.ravel(), j.ravel()
                target = y[i, j] / base[i]
                ok = ~np.isnan(target)
                i, j, target = i[ok], j[ok], target[ok]
                X = self.rows(i, j, rule[i, j] / base[i], factor[i, j])
                model = HistGradientBoostingRegressor(
                    loss=self.loss, max_iter=self.max_iter, learning_rate=0.06, min_samples_leaf=40,
                    categorical_features=[8], early_stopping=False, random_state=0)
                self.models[signal, m, a] = model.fit(X, target)
        return self

    def predict(self, signal, i, j, rule, factor, base):
        """i：原来的表号；j：第几天；rule、factor、base：和 i 一一对应。"""
        out = np.full(len(i), np.nan)
        month = np.array([self.panel.days[k].replace(day=1) for k in j])
        for (s, m, a), model in self.models.items():
            if s != signal:
                continue
            pick = (month == a) & (self.panel.meter[i] == m)
            if pick.any():
                X = self.rows(i[pick], j[pick], rule[pick] / base[pick], factor[pick])
                out[pick] = np.maximum(model.predict(X), 0) * base[pick]
        return out
