"""按设计稿第 3 节给五个候选站点打分，结果写进 results/site_selection.json。"""
import json

import _path  # noqa: F401
from energywatch import config
from energywatch.db import connect
from energywatch.load import site_report

out = config.RESULTS / "site_selection.json"
tmp = config.ROOT / "data" / "select.duckdb"
reports = []
for site in config.CANDIDATE_SITES:
    tmp.unlink(missing_ok=True)
    con = connect(tmp)
    reports.append(site_report(con, site))
    con.close()
    print(reports[-1], flush=True)
tmp.unlink(missing_ok=True)
ok = [r for r in reports if r["weather_share"] >= config.WEATHER_SHARE_MIN]
key = "qualified_5pct" if max(r["qualified_5pct"] for r in ok) >= config.MIN_QUALIFIED else "qualified_10pct"
best = min(ok, key=lambda r: (-r[key], r["median_bad_share"]))
out.write_text(json.dumps({"rule": key, "chosen": best["site"], "sites": reports}, ensure_ascii=False, indent=1),
               encoding="utf-8", newline="\n")
print("选中", best["site"])
