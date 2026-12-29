"""坏数据标签和小时变天。"""
from datetime import datetime, timedelta

from energywatch import config
from energywatch.db import run_sql
from energywatch.load import make_calendar


def fill(con, building, meter, start, values):
    t = datetime.fromisoformat(start)
    con.executemany("INSERT INTO reading VALUES (?, ?, ?, ?)",
                    [(building, meter, t + timedelta(hours=i), v) for i, v in enumerate(values)])


def flags(con, building="A", meter="electricity"):
    return [r[0] for r in con.execute("SELECT flag FROM hour_flag WHERE building_id = ? AND meter = ? ORDER BY ts",
                                      [building, meter]).fetchall()]


def wave(n, start=10.0):
    return [start + (i % 7) for i in range(n)]


def test_missing_negative_and_zero(empty):
    fill(empty, "A", "electricity", "2017-01-02", [10, None, -3, 0, 12])
    fill(empty, "A", "chilledwater", "2017-01-02", [10, 0, 0, 0, 12])
    run_sql(empty, "01_hour_flag.sql")
    assert flags(empty) == ["ok", "missing", "negative", "zero", "ok"]
    assert flags(empty, meter="chilledwater") == ["ok"] * 5, "冷冻水为 0 是正常的"


def test_stuck_needs_24_same_hours(empty):
    fill(empty, "A", "electricity", "2017-01-02", wave(5) + [9.0] * 23 + wave(5))
    fill(empty, "B", "electricity", "2017-01-02", wave(5) + [9.0] * 24 + wave(5))
    fill(empty, "A", "chilledwater", "2017-01-02", wave(5) + [0.0] * 40 + wave(5))
    run_sql(empty, "01_hour_flag.sql")
    assert "stuck" not in flags(empty)
    assert flags(empty, "B").count("stuck") == 24
    assert "stuck" not in flags(empty, meter="chilledwater"), "一直是 0 不算卡住"


def test_same_value_twice_apart_is_not_one_run(empty):
    fill(empty, "A", "electricity", "2017-01-02", [9.0] * 15 + [8.0] + [9.0] * 15)
    run_sql(empty, "01_hour_flag.sql")
    assert "stuck" not in flags(empty)


def test_spike_line_comes_from_training_period_only(empty):
    fill(empty, "A", "electricity", "2017-02-01", wave(200))
    fill(empty, "A", "electricity", "2017-06-01", [100.0] + wave(20) + [60.0] * 3)
    run_sql(empty, "01_hour_flag.sql")
    f = flags(empty)
    assert f[200] == "spike"          # 100 > 4 × 16
    assert f[-3:] == ["ok"] * 3       # 60 < 64
    assert f.count("spike") == 1


def build_daily(con):
    run_sql(con, "01_hour_flag.sql")
    make_calendar(con)
    con.execute("CREATE TABLE weather_hour AS SELECT DISTINCT ts, hour(ts)::DOUBLE AS temp_c, 5.0 AS dew_c FROM reading")
    run_sql(con, "03_daily.sql")
    return {r[0].isoformat(): r[1:] for r in con.execute(
        "SELECT d, kwh_day, kwh_night, temp_c, good_hours FROM daily ORDER BY d").fetchall()}


def test_day_total_scales_up_when_a_few_hours_are_missing(empty):
    good = [2.0 if h < 6 else 4.0 + h % 2 for h in range(24)]
    four_gone = [None if h in (10, 12, 14, 16) else v for h, v in enumerate(good)]
    five_gone = [None if h in (10, 12, 14, 16, 18) else v for h, v in enumerate(good)]
    fill(empty, "A", "electricity", "2017-01-02", good + four_gone + five_gone)
    d = build_daily(empty)
    assert d["2017-01-02"][0] == sum(good) and d["2017-01-02"][1] == 12.0
    seen = [v for v in four_gone if v is not None]
    assert abs(d["2017-01-03"][0] - sum(seen) / 20 * 24) < 1e-9
    assert d["2017-01-04"][0] is None, "有效小时不到 20 个就不算"
    assert d["2017-01-02"][2] == 11.5


def test_night_needs_five_hours(empty):
    day = [2.0 + h * 0.1 for h in range(24)]
    fill(empty, "A", "electricity", "2017-01-02", [None if h in (1, 2) else v for h, v in enumerate(day)])
    d = build_daily(empty)
    assert d["2017-01-02"][0] is not None and d["2017-01-02"][1] is None


def test_calendar_marks_weekend_and_holidays(empty):
    make_calendar(empty)
    get = lambda x: empty.execute("SELECT dow, is_weekend, is_holiday FROM calendar WHERE d = ?::DATE", [x]).fetchone()  # noqa: E731
    assert get("2017-09-04") == (1, False, True)     # 劳动节，周一
    assert get("2017-09-09") == (6, True, False)
    assert get("2017-12-27") == (3, False, True)     # 圣诞到元旦之间按放假算
    assert empty.execute("SELECT count(*) FROM calendar").fetchone()[0] == 731
    assert config.HOLD_START.isoformat() == "2017-09-01"


def test_health_report_counts_every_reason(empty):
    fill(empty, "A", "electricity", "2017-01-02", [10, None, -3, 0, 12, 13, 14, 15])
    fill(empty, "B", "electricity", "2017-01-02", wave(8))
    run_sql(empty, "01_hour_flag.sql")
    a, b = run_sql(empty, "02_meter_health.sql").fetchall()
    assert a[:2] == ("A", "electricity") and a[2:8] == (8, 1, 1, 1, 0, 0) and a[8] == 3 / 8 and a[9] == 1
    assert b[8] == 0
