"""两条规则的预期值，和四种算法共用的报警办法。口径见 docs/design.md 第 6 节。

所有函数都吃「行是表、列是天」的数组。插了假故障的数据只是多几行，用的是同一份代码。
"""
import numpy as np

from . import config


def nanmedian(a):
    """最后一维的中位数，跳过 NaN。用排序做，比 np.nanmedian 快很多。"""
    s = np.sort(a, axis=-1)  # NaN 会排到最后
    n = np.sum(~np.isnan(a), axis=-1)
    lo = np.take_along_axis(s, np.maximum((n - 1) // 2, 0)[..., None], -1)[..., 0]
    hi = np.take_along_axis(s, np.minimum(n // 2, a.shape[-1] - 1)[..., None], -1)[..., 0]
    out = (lo + hi) / 2
    return np.where(n > 0, out, np.nan)


CHUNK = 300  # 一次最多算这么多行，省内存


def same_weekday_expected(y, weeks):
    """规则一：过去 weeks 周同一个星期几的中位数。有效的不到一半就不给预期。"""
    if len(y) > CHUNK:
        return np.concatenate([same_weekday_expected(y[i:i + CHUNK], weeks) for i in range(0, len(y), CHUNK)])
    past = np.full((weeks,) + y.shape, np.nan)
    for k in range(1, weeks + 1):
        past[k - 1, :, 7 * k:] = y[:, :-7 * k]
    past = np.moveaxis(past, 0, -1)
    enough = np.sum(~np.isnan(past), axis=-1) >= weeks / 2
    return np.where(enough, nanmedian(past), np.nan)


def ratio_for_factor(y, expected, base):
    """算全园共同变化时用的「实际 ÷ 预期」；预期太小的表不参加，免得除出离谱的数。"""
    ok = expected >= config.SMALL_EXPECTED * base[:, None]
    return np.where(ok, y / np.where(ok, expected, 1.0), np.nan)


def campus_factor(ratio, group):
    """每种表每天一个数：全园这种表「实际 ÷ 预期」的中位数。返回和 ratio 同形状。"""
    out = np.empty_like(ratio)
    for g in np.unique(group):
        rows = group == g
        out[rows] = nanmedian(ratio[rows].T)[None, :]
    return np.where(np.isnan(out), 1.0, out)


def windows(a, width):
    """每一天对应它前面 width 天（不含当天）。最前面不够的补 NaN。"""
    padded = np.concatenate([np.full((a.shape[0], width), np.nan), a[:, :-1]], axis=1)
    return np.lib.stride_tricks.sliding_window_view(padded, width, axis=1)


def anomaly_score(y, expected, base, width, smooth, first=0):
    """（偏差 − 近期偏差中位数）÷ 离差。只算第 first 列以后的，前面填 NaN。"""
    if len(y) > CHUNK:
        return np.concatenate([anomaly_score(y[i:i + CHUNK], expected[i:i + CHUNK], base[i:i + CHUNK],
                                             width, smooth, first) for i in range(0, len(y), CHUNK)])
    err = y - expected
    start = max(first - smooth + 1, 0)
    past_err = windows(err, width)[:, start:]
    centre = nanmedian(past_err)
    mad = nanmedian(np.abs(past_err - centre[..., None]))
    typical = np.fmax(nanmedian(windows(y, width)[:, start:]), base[:, None])
    scale = np.fmax(1.4826 * mad, config.SCALE_FLOOR * typical)
    enough = np.sum(~np.isnan(past_err), axis=-1) >= width / 2
    z = np.where(enough, (err[:, start:] - centre) / scale, np.nan)
    if smooth > 1:
        today = np.isnan(z)
        z = np.nanmean(_last_days(z, smooth), axis=-1)
        z[today] = np.nan
    out = np.full(y.shape, np.nan)
    out[:, first:] = z[:, first - start:]
    return out


def _last_days(z, n):
    """每一天和它前面 n-1 天。整行都是 NaN 的先填 0，外面会再盖回 NaN。"""
    padded = np.concatenate([np.full((z.shape[0], n - 1), np.nan), z], axis=1)
    w = np.lib.stride_tricks.sliding_window_view(padded, n, axis=1).copy()
    w[np.all(np.isnan(w), axis=-1)] = 0.0
    return w


def combine(day_score, night_score):
    """全天和夜间取大的；夜间没数就只看全天。"""
    return np.where(np.isnan(day_score), np.nan, np.fmax(day_score, night_score))


def persist(score, days):
    """连续 days 天都超线才报 = 拿这几天里最低的那个分数去比报警线。中间缺一天就不报。"""
    if days == 1:
        return score
    padded = np.concatenate([np.full((score.shape[0], days - 1), np.nan), score], axis=1)
    return np.min(np.lib.stride_tricks.sliding_window_view(padded, days, axis=1), axis=-1)


def quota(budget):
    """把「每栋楼每周几个报警日」换成「每块表每天报警的比例」：三种表平分，一周七天。"""
    return budget / len(config.METERS) / 7


def threshold(score, share):
    """报警线：让 score 里超过它的比例不超过 share。"""
    s = np.sort(score[~np.isnan(score)])[::-1]
    return s[int(np.floor(share * len(s)))]
