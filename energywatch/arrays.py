"""把 daily 表搬进数组：行是一块表，列是一天。"""
from dataclasses import dataclass
from datetime import date, timedelta

import numpy as np

from . import config


@dataclass
class Panel:
    building: np.ndarray   # 每块表属于哪栋楼
    meter: np.ndarray      # 每块表是哪种表
    days: list             # 每一列是哪一天
    use: dict              # {"day": [表, 天], "night": [表, 天]}，没数的是 NaN
    weather: dict          # temp_c / temp_max / temp_min / dew_c，每天一个数
    dow: np.ndarray        # 1 是周一，7 是周日
    holiday: np.ndarray
    sqm: np.ndarray
    usage: np.ndarray      # 楼的类型

    def col(self, day):
        return (day - self.days[0]).days

    @property
    def base_year_mean(self):
        """2016 年日均用量，当作这块表的「个头」。"""
        n = min(self.col(date(2017, 1, 1)), len(self.days))
        return {s: np.nanmean(y[:, :n], axis=1) for s, y in self.use.items()}


def load_panel(con, until=None):
    """until：只读到这一天（含）。调参时传调参期最后一天，留出期的数根本不进内存。"""
    until = until or config.DATA_END
    keys = con.execute("""SELECT DISTINCT building_id, meter, sqm, usage FROM daily JOIN building USING (building_id)
                          ORDER BY meter, building_id""").fetchall()
    row = {(b, m): i for i, (b, m, *_) in enumerate(keys)}
    n_days = (until - config.DATA_START).days + 1
    use = {s: np.full((len(keys), n_days), np.nan) for s in ("day", "night")}
    cur = con.execute("""SELECT building_id, meter, d, kwh_day, kwh_night FROM daily WHERE d <= ?""", [until])
    for b, m, d, kd, kn in cur.fetchall():
        i, j = row[b, m], (d - config.DATA_START).days
        if kd is not None:
            use["day"][i, j] = kd
        if kn is not None:
            use["night"][i, j] = kn
    w = con.execute("""SELECT DISTINCT d, temp_c, temp_max, temp_min, dew_c, dow, is_holiday
                       FROM daily WHERE d <= ? ORDER BY d""", [until]).fetchall()
    assert len(w) == n_days, "日历缺天"
    cols = list(zip(*w))
    return Panel(
        building=np.array([k[0] for k in keys]), meter=np.array([k[1] for k in keys]),
        days=[config.DATA_START + timedelta(days=i) for i in range(n_days)], use=use,
        weather={n: np.array(cols[i + 1], dtype=float) for i, n in
                 enumerate(["temp_c", "temp_max", "temp_min", "dew_c"])},
        dow=np.array(cols[5]), holiday=np.array(cols[6]), sqm=np.array([k[2] for k in keys], dtype=float),
        usage=np.array([k[3] for k in keys]))
