"""把宽表（一栋楼一列）变成长表（一行一个读数），并按设计稿第 3 节选站点。"""
import csv

from . import config
from .db import connect, rows, run_sql

RAW_METER_FILES = ["electricity", "chilledwater", "steam", "hotwater"]


def _csv(name):
    return (config.RAW / f"{name}.csv").as_posix()


def load_site(con, site):
    """读一个站点的四种表，只留清单里同时有电、冷、热的楼。热力表：有蒸汽用蒸汽，没有用热水。"""
    con.execute(f"""
        CREATE OR REPLACE TABLE building AS
        SELECT building_id, split_part(building_id, '_', 3) AS name, primaryspaceusage AS usage,
               sub_primaryspaceusage AS sub_usage, sqm, sqft, yearbuilt,
               electricity = 'Yes' AS has_electricity, chilledwater = 'Yes' AS has_chilledwater,
               steam = 'Yes' AS has_steam, hotwater = 'Yes' AS has_hotwater
        FROM read_csv('{_csv("metadata")}', header=true)
        WHERE site_id = '{site}'""")
    con.execute("CREATE OR REPLACE TABLE reading (building_id VARCHAR, meter VARCHAR, ts TIMESTAMP, kwh DOUBLE)")
    want = {r["building_id"] for r in rows(con, """
        SELECT building_id FROM building
        WHERE has_electricity AND has_chilledwater AND (has_steam OR has_hotwater)""")}
    has_steam = {r["building_id"] for r in rows(con, "SELECT building_id FROM building WHERE has_steam")}
    for f in RAW_METER_FILES:
        with open(config.RAW / f"{f}.csv", newline="") as fh:
            header = next(csv.reader(fh))
        cols = [c for c in header if c in want and not (f == "hotwater" and c in has_steam)]
        if not cols:
            continue
        meter = f if f in ("electricity", "chilledwater") else "heat"
        listed = ", ".join(f'"{c}"' for c in cols)
        typed = ", ".join(f'"{c}"::DOUBLE AS "{c}"' for c in cols)  # 整列没数的会被认成文字，统一转成小数
        con.execute(f"""
            INSERT INTO reading
            WITH wide AS (
                SELECT timestamp::TIMESTAMP AS ts, {typed}
                FROM read_csv('{_csv(f)}', header=true, sample_size=-1)
            )
            SELECT building_id, '{meter}', ts, kwh
            FROM wide UNPIVOT INCLUDE NULLS (kwh FOR building_id IN ({listed}))""")
    con.execute(f"""
        CREATE OR REPLACE TABLE weather_hour AS
        SELECT timestamp::TIMESTAMP AS ts, airTemperature AS temp_c, dewTemperature AS dew_c
        FROM read_csv('{_csv("weather")}', header=true, sample_size=-1) WHERE site_id = '{site}'""")


def site_report(con, site):
    """一个站点的合格楼数。坏小时的算法就是 sql/01 和 sql/02，不另写一份。"""
    load_site(con, site)
    run_sql(con, "01_hour_flag.sql")
    health = rows(con, "SELECT * FROM (" + (config.SQL / "02_meter_health.sql").read_text(encoding="utf-8")
                  .rstrip().rstrip(";") + ")")
    n_hours = ((config.DATA_END - config.DATA_START).days + 1) * 24
    weather = con.execute("SELECT count(temp_c) FROM weather_hour").fetchone()[0] / n_hours
    worst = {}
    for h in health:
        assert h["hours"] == n_hours, (h["building_id"], h["meter"], h["hours"])
        worst.setdefault(h["building_id"], {})[h["meter"]] = h["bad_share"]
    full = {b: max(m.values()) for b, m in worst.items() if len(m) == 3}
    shares = sorted(h["bad_share"] for h in health)
    return {
        "site": site, "three_meter_buildings": len(full), "weather_share": round(weather, 4),
        "qualified_5pct": sum(v <= 0.05 for v in full.values()),
        "qualified_10pct": sum(v <= 0.10 for v in full.values()),
        "median_bad_share": round(shares[len(shares) // 2], 4),
        "duplicate_rows": con.execute("""SELECT count(*) FROM (SELECT 1 FROM reading
            GROUP BY building_id, meter, ts HAVING count(*) > 1)""").fetchone()[0],
    }


HEALTH = "02_meter_health.sql"

# 美国联邦假日（按休假那天算），加上感恩节次日和 12-24 至 12-31 这段大家默认放假的日子。
# 2017-01-01 是周日，补休在 1-02，所以 1-01 只算周末，没有另标假日。
# 联邦假日日期：https://www.opm.gov/policy-data-oversight/pay-leave/federal-holidays/ （2016、2017 年表）
HOLIDAYS = {
    "2016-01-01": "元旦", "2016-01-18": "马丁·路德·金纪念日", "2016-02-15": "总统日",
    "2016-05-30": "阵亡将士纪念日", "2016-07-04": "独立日", "2016-09-05": "劳动节",
    "2016-10-10": "哥伦布日", "2016-11-11": "退伍军人节", "2016-11-24": "感恩节", "2016-12-26": "圣诞节补休",
    "2017-01-02": "元旦补休", "2017-01-16": "马丁·路德·金纪念日", "2017-02-20": "总统日",
    "2017-05-29": "阵亡将士纪念日", "2017-07-04": "独立日", "2017-09-04": "劳动节",
    "2017-10-09": "哥伦布日", "2017-11-10": "退伍军人节补休", "2017-11-23": "感恩节", "2017-12-25": "圣诞节",
}


def make_calendar(con):
    con.execute(f"""
        CREATE OR REPLACE TABLE calendar AS
        SELECT d::DATE AS d, isodow(d) AS dow, isodow(d) >= 6 AS is_weekend, FALSE AS is_holiday
        FROM range(DATE '{config.DATA_START}', DATE '{config.DATA_END}' + INTERVAL 1 DAY, INTERVAL 1 DAY) t(d)""")
    for day in HOLIDAYS:
        con.execute("UPDATE calendar SET is_holiday = TRUE WHERE d = ?::DATE", [day])
    con.execute("""UPDATE calendar SET is_holiday = TRUE
                   WHERE d IN (DATE '2016-11-25', DATE '2017-11-24')
                      OR (month(d) = 12 AND day(d) >= 24)""")


def keep_qualified(con):
    """按坏小时比例和面积留下合格楼；整列读数一样的两块表只留第一栋。返回处理记录。"""
    health = rows(con, "SELECT * FROM (" + (config.SQL / HEALTH).read_text(encoding="utf-8").rstrip().rstrip(";") + ")")
    con.execute(f"""
        CREATE OR REPLACE TEMP TABLE qualified AS
        SELECT h.building_id
        FROM hour_flag h JOIN building b USING (building_id)
        WHERE b.sqm > 0
        GROUP BY h.building_id, h.meter
        HAVING COUNT(*) FILTER (flag <> 'ok') <= {config.BAD_SHARE_MAX} * COUNT(*)""")
    con.execute("""CREATE OR REPLACE TEMP TABLE keep AS
                   SELECT building_id FROM qualified GROUP BY 1 HAVING COUNT(*) = 3""")
    twins = rows(con, """
        WITH sig AS (
            SELECT building_id, meter, sum(hash(ts, kwh)::HUGEINT) AS s
            FROM reading SEMI JOIN keep USING (building_id) GROUP BY ALL)
        SELECT a.building_id AS first, b.building_id AS second, a.meter
        FROM sig a JOIN sig b ON a.meter = b.meter AND a.s = b.s AND a.building_id < b.building_id
        ORDER BY ALL""")
    for t in twins:
        con.execute("DELETE FROM keep WHERE building_id = ?", [t["second"]])
    for table in ("reading", "hour_flag", "building"):
        con.execute(f"DELETE FROM {table} WHERE building_id NOT IN (SELECT building_id FROM keep)")
    return health, twins
