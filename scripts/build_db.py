"""原始文件变成 data/energy.duckdb：选中的站点、贴标签、留合格楼、小时变天。体检结果写进 results/。"""
import csv
import json

import _path  # noqa: F401
from energywatch import config
from energywatch.db import connect, rows, run_sql
from energywatch.load import keep_qualified, load_site, make_calendar

site = json.loads((config.RESULTS / "site_selection.json").read_text(encoding="utf-8"))["chosen"]
tmp = config.DB.with_suffix(".building")
tmp.unlink(missing_ok=True)
con = connect(tmp)
load_site(con, site)
run_sql(con, "01_hour_flag.sql")
make_calendar(con)
health, twins = keep_qualified(con)
run_sql(con, "03_daily.sql")

with open(config.RESULTS / "meter_health.csv", "w", encoding="utf-8", newline="") as f:
    w = csv.DictWriter(f, fieldnames=list(health[0]), lineterminator="\n")
    w.writeheader()
    for h in health:
        w.writerow({**h, "bad_share": round(h["bad_share"], 5)})

kept = {r["building_id"] for r in rows(con, "SELECT building_id FROM building")}
flags = {}
for r in rows(con, "SELECT meter, flag, COUNT(*) AS n FROM hour_flag GROUP BY ALL ORDER BY ALL"):
    flags.setdefault(r["meter"], {})[r["flag"]] = r["n"]
days = {r["meter"]: {"meter_days": r["n"], "usable": r["ok"]} for r in rows(
    con, "SELECT meter, COUNT(*) AS n, COUNT(kwh_day) AS ok FROM daily GROUP BY 1 ORDER BY 1")}
area = rows(con, "SELECT MIN(sqm / sqft) AS lo, MAX(sqm / sqft) AS hi, MIN(sqm) AS min_sqm, MAX(sqm) AS max_sqm, "
                 "SUM(sqm) AS total_sqm FROM building")[0]
summary = {
    "site": site, "three_meter_buildings": len({h["building_id"] for h in health}), "kept_buildings": len(kept),
    "dropped": sorted({h["building_id"] for h in health} - kept),
    "hours": sum(sum(v.values()) for v in flags.values()), "flags": flags, "days": days,
    "same_series_pairs": twins, "area": area,
    "usage": {r["usage"]: r["n"] for r in rows(
        con, "SELECT usage, COUNT(*) AS n FROM building GROUP BY 1 ORDER BY 2 DESC")},
    "electricity_gap_days_top": [
        {"day": str(r["d"]), "meters_without_day": r["n"]} for r in rows(con, """
            SELECT d, COUNT(*) AS n FROM daily WHERE meter = 'electricity' AND kwh_day IS NULL
            GROUP BY d ORDER BY n DESC, d LIMIT 10""")],
}
(config.RESULTS / "data_health.json").write_text(json.dumps(summary, ensure_ascii=False, indent=1) + "\n",
                                                 encoding="utf-8", newline="\n")
con.close()
tmp.replace(config.DB)
print(json.dumps(summary, ensure_ascii=False)[:1500])
