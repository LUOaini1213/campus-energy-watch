"""整个站点的单位对不对？拿 2016 年每平方米用能，和同一数据集里的其他站点比。结果写进 results/unit_check.json。"""
import csv
import json

import _path  # noqa: F401
from energywatch import config
from energywatch.db import connect, rows
from energywatch.load import RAW_METER_FILES, _csv

con = connect(":memory:")
con.execute(f"CREATE TABLE b AS SELECT building_id, site_id, sqm FROM read_csv('{_csv('metadata')}', header=true)")
out = {}
for f in RAW_METER_FILES:
    with open(config.RAW / f"{f}.csv", newline="") as fh:
        cols = next(csv.reader(fh))[1:]
    means = ", ".join(f'AVG("{c}"::DOUBLE) AS "{c}"' for c in cols)
    con.execute(f"""CREATE OR REPLACE TABLE w AS SELECT {means}
                    FROM read_csv('{_csv(f)}', header=true, sample_size=-1) WHERE timestamp < '2017-01-01'""")
    con.execute("CREATE OR REPLACE TABLE long AS UNPIVOT w ON COLUMNS(*) INTO NAME building_id VALUE mean_kwh")
    out[f] = {r["site_id"]: {"meters": r["n"], "median_kwh_per_sqm": round(r["med"], 1)} for r in rows(con, """
        SELECT site_id, COUNT(*) AS n, MEDIAN(mean_kwh * 8784 / sqm) AS med
        FROM long JOIN b USING (building_id) WHERE mean_kwh > 0 GROUP BY 1 HAVING COUNT(*) >= 10 ORDER BY med DESC""")}
(config.RESULTS / "unit_check.json").write_text(json.dumps(out, ensure_ascii=False, indent=1) + "\n", encoding="utf-8",
                                                newline="\n")
print(json.dumps(out)[:1500])
