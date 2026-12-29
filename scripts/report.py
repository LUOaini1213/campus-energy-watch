"""跑指标、报警、案例的查询，把结果写进 results/。网页和说明里的数都从这里来，不碰评估结果。"""
import csv
import json

import _path  # noqa: F401
import numpy as np

from energywatch import config
from energywatch.db import connect, rows, run_sql, sql_text

con = connect(read_only=True)


def table(name, **params):
    cur = run_sql(con, name, **params)
    names = [d[0] for d in cur.description]
    return [dict(zip(names, r)) for r in cur.fetchall()]


def tidy(v, digits=4):
    if isinstance(v, float):
        return round(v, digits)
    return v if isinstance(v, (int, bool, str)) or v is None else str(v)


def write_csv(name, data):
    with open(config.RESULTS / name, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(data[0]), lineterminator="\n")
        w.writeheader()
        w.writerows({k: tidy(v) for k, v in r.items()} for r in data)


def rounded(o):
    """小数留 6 位，每次重算出来的文件才会一模一样。"""
    if isinstance(o, float):
        return round(o, 6)
    if isinstance(o, dict):
        return {k: rounded(v) for k, v in o.items()}
    return [rounded(v) for v in o] if isinstance(o, (list, tuple)) else o


def write_json(name, obj, indent=1):
    obj = rounded(obj)
    text = json.dumps(obj, ensure_ascii=False, indent=indent, default=str,
                      separators=None if indent else (",", ":"))
    (config.RESULTS / name).write_text(text + "\n", encoding="utf-8", newline="\n")


# 指标：2017 年一整年
eui = {(r["building_id"], r["meter"]): r for r in table("04_eui_rank.sql", year=2017)}
night = {(r["building_id"], r["meter"]): r for r in table("05_night_weekend.sql", year=2017)}
change = {(r["building_id"], r["meter"]): r for r in table("06_weather_change.sql")}
metrics = [{
    "building_id": k[0], "usage": e["usage"], "meter": k[1], "sqm": e["sqm"], "kwh_per_sqm": e["kwh_per_sqm"],
    "peer_median": e["peer_median"], "peer_rank": e["peer_rank"], "peers": e["peers"],
    "night_share": night[k]["night_share"], "weekend_ratio": night[k]["weekend_ratio"],
    "plain_change": change[k]["plain_change"], "weather_adjusted_change": change[k]["weather_adjusted_change"],
    "extra_kwh_vs_last_year": change[k]["extra_kwh"], "matched_days": change[k]["matched_days"],
} for k, e in sorted(eui.items())]
write_csv("metrics_2017.csv", metrics)

# 报警合成一件件事：选中的算法、分步上线的组合各一份
hold = dict(first=config.HOLD_START, last=config.HOLD_END)
events = table("10_alarm_events.sql", **hold)
stepwise_sql = sql_text("10_alarm_events.sql").replace("FROM alarm\n", "FROM alarm_stepwise\n").replace(
    "JOIN alarm a", "JOIN alarm_stepwise a")
assert stepwise_sql.count("alarm_stepwise") == 2
stepwise = rows(con, stepwise_sql, hold)
for e in events:   # 前后 7 天有没有坏数据
    e["bad_hours_near"] = con.execute(
        "SELECT COUNT(*) FROM hour_flag WHERE building_id = ? AND meter = ? AND flag <> 'ok' "
        "AND ts::DATE BETWEEN ?::DATE - 7 AND ?::DATE + 7",
        [e["building_id"], e["meter"], e["from_day"], e["to_day"]]).fetchone()[0]
write_csv("alarm_events.csv", events)
write_csv("alarm_events_stepwise.csv", stepwise)

# 案例：第一件按设计稿第 9 节的规则挑；第二件是规则排第二的
eligible = [e for e in events if e["span_days"] >= 5 and e["bad_hours_near"] == 0]
cases = []
for e in eligible[:2]:
    p = {"building": e["building_id"], "meter": e["meter"], "from": str(e["from_day"])}
    run = table("case/5_first_last.sql", **p)
    long_run = run and str(run[0]["first_night"]) == p["from"] and run[0]["nights"] > e["span_days"]
    p["to"] = str(run[0]["last_night"]) if long_run else str(e["to_day"])   # 报警停了但夜间还高，就看到真正结束
    before = dict(before_from=str(e["from_day"] - np.timedelta64(28, "D").astype(object)),
                  before_to=str(e["from_day"] - np.timedelta64(2, "D").astype(object)))
    info = rows(con, "SELECT building_id, name, usage, sub_usage, sqm FROM building WHERE building_id = ?", [p["building"]])[0]
    cases.append({
        "building": info, "params": {**p, **before}, "event": e,
        "which_meter": table("case/1_which_meter.sql", **p), "weather": table("case/2_weather.sql", **p),
        "campus": table("case/3_campus.sql", **p), "history": table("case/4_history.sql", **p)[0],
        "first_last": run[0] if run else None, "hours": table("12_case_hours.sql", **p, **before),
        "days": rows(con, """SELECT d.d, d.temp_c, MAX(a.kwh) AS kwh, MAX(a.expected) AS expected,
                                    MAX(d.kwh_night) / 6 AS night_per_hour, BOOL_OR(a.is_alarm) AS is_alarm
                             FROM daily d JOIN alarm a USING (building_id, meter, d)
                             WHERE d.building_id = ? AND d.meter = ? AND d.d BETWEEN ?::DATE - 30 AND ?::DATE + 21
                             GROUP BY ALL ORDER BY 1""", [p["building"], p["meter"], p["from"], p["to"]]),
        "around_start": rows(con, """SELECT meter, ts, kwh FROM hour_flag
                                     WHERE building_id = ? AND ts::DATE BETWEEN ?::DATE - 3 AND ?::DATE + 1
                                     ORDER BY meter, ts""", [p["building"], p["from"], p["from"]]),
    })
write_json("cases.json", {"skipped_before_first": [
    {k: tidy(v) for k, v in e.items()} for e in events[: events.index(eligible[0])]], "cases": cases})

# 网页用的数：分步上线那一版，留出期每天每块表的实际、预期、报没报
days = [str(r[0]) for r in con.execute("SELECT DISTINCT d FROM daily WHERE d BETWEEN ? AND ? ORDER BY d",
                                       [config.HOLD_START, config.HOLD_END]).fetchall()]
at = {d: i for i, d in enumerate(days)}
page = {"days": days, "usd": {k: round(v, 5) for k, v in config.USD_PER_KWH.items()}, "buildings": []}
line = {}
for b, m, d, k, e, a in con.execute(
        "SELECT building_id, meter, d, kwh, expected, is_alarm FROM alarm_stepwise WHERE d BETWEEN ? AND ? ORDER BY ALL",
        [config.HOLD_START, config.HOLD_END]).fetchall():
    s = line.setdefault((b, m), {"use": [None] * len(days), "exp": [None] * len(days), "alarm": []})
    i = at[str(d)]
    s["use"][i] = None if k is None else round(k)
    s["exp"][i] = None if e is None else round(e)
    if a:
        s["alarm"].append(i)
usage_cn = {"Education": "教学", "Entertainment/public assembly": "场馆", "Lodging/residential": "宿舍",
            "Office": "办公", "Public services": "图书馆"}
by_building = {}
for r in metrics:
    by_building.setdefault(r["building_id"], {})[r["meter"]] = r
for b, m in sorted(by_building.items()):
    page["buildings"].append({
        "id": b, "name": b.split("_")[2], "usage": usage_cn[m["electricity"]["usage"]], "sqm": round(m["electricity"]["sqm"]),
        "meters": {k: {**line[b, k], "sqmUse": round(v["kwh_per_sqm"], 1), "peer": round(v["peer_median"], 1),
                       "rank": v["peer_rank"], "peers": v["peers"], "night": round(v["night_share"], 3),
                       "weekend": round(v["weekend_ratio"], 3), "change": round(v["weather_adjusted_change"], 3)}
                   for k, v in m.items()}})
write_json("page_data.json", page, indent=None)

# 说明里要用的汇总
found = list(csv.DictReader(open(config.RESULTS / "holdout_cases.csv", encoding="utf-8")))


def compare(meter, a, b, col="equal"):
    """某种表上两种算法的查全和差的区间（按楼重抽）。"""
    part = [r for r in found if r["meter"] == meter]
    names = sorted({r["building_id"] for r in part})
    d = {n: [] for n in names}
    for r in part:
        d[r["building_id"]].append((int(r[f"{a}_{col}"]) > 0) - (int(r[f"{b}_{col}"]) > 0))
    total, count = np.array([sum(d[n]) for n in names]), np.array([len(d[n]) for n in names])
    pick = np.random.default_rng(config.SEED_BOOT).integers(0, len(names), size=(1000, len(names)))
    g = total[pick].sum(1) / count[pick].sum(1)
    rate = {m: float(np.mean([int(r[f"{m}_{col}"]) > 0 for r in part])) for m in (a, b)}
    return {**rate, "gap": float(total.sum() / count.sum()), "low": float(np.quantile(g, 0.025)),
            "high": float(np.quantile(g, 0.975))}


def recall_at(method, meter, size, col):
    part = [int(r[f"{method}_{col}"]) for r in found if r["meter"] == meter and r["size"] == size]
    return float(np.mean(np.array(part) > 0))


elec = [r for r in metrics if r["meter"] == "electricity"]


def slow_change(r):
    """电比去年多一成以上的楼：按月看日均用电，哪个月和前一个月比涨得最多。"""
    months = rows(con, """
        WITH m AS (SELECT date_trunc('month', d)::DATE AS month, AVG(kwh_day) AS kwh_day, AVG(kwh_night) / 6 AS night_per_hour
                   FROM daily WHERE building_id = ? AND meter = 'electricity' GROUP BY 1)
        SELECT *, kwh_day - LAG(kwh_day) OVER (ORDER BY month) AS step FROM m ORDER BY month""", [r["building_id"]])
    jump = max((m for m in months if m["month"].year == 2017), key=lambda m: m["step"])
    before = months[months.index(jump) - 1]
    rang = [x[0] for x in con.execute("""
        SELECT d FROM alarm_stepwise WHERE building_id = ? AND meter = 'electricity' AND is_alarm
          AND d BETWEEN ?::DATE - 31 AND ?::DATE + 30 ORDER BY d""", [r["building_id"], jump["month"], jump["month"]]).fetchall()]
    return {"building": r["building_id"], "usage": usage_cn[r["usage"]], "change": round(r["weather_adjusted_change"], 4),
            "extra_kwh": round(r["extra_kwh_vs_last_year"]), "extra_usd": round(r["extra_kwh_vs_last_year"] * config.USD_PER_KWH_ELEC),
            "jump_month": str(jump["month"])[:7], "before": round(before["kwh_day"]), "after": round(jump["kwh_day"]),
            "night_before": round(before["night_per_hour"]), "night_after": round(jump["night_per_hour"]),
            "alarm_first": str(rang[0]) if rang else None, "alarm_last": str(rang[-1]) if rang else None, "alarm_days": len(rang),
            "monthly": [[str(m["month"])[:7], round(m["kwh_day"])] for m in months]}


slow = sorted((r for r in elec if r["weather_adjusted_change"] >= 0.10), key=lambda r: -r["extra_kwh_vs_last_year"])
total_use = {r["meter"]: r["kwh"] for r in rows(con, "SELECT meter, SUM(kwh_day) AS kwh FROM daily WHERE year(d) = 2017 GROUP BY 1")}
med = lambda key, m: float(np.median([r[key] for r in metrics if r["meter"] == m]))  # noqa: E731
summary = {
    "tree_minus_rule1_by_meter": {m: compare(m, "boosting", "rule1") for m in config.METERS},
    "stepwise_electricity": {
        "recall": compare("electricity", "boosting", "rule1", "carried"),
        "by_size": {s: recall_at("rule1", "electricity", s, "carried") for s in ("0.1", "0.2", "0.4")}},
    "medians_2017": {m: {k: med(k, m) for k in ("kwh_per_sqm", "night_share", "weekend_ratio", "weather_adjusted_change")}
                     for m in config.METERS},
    "campus_change": {m: {
        "plain": float(np.average([r["plain_change"] for r in metrics if r["meter"] == m])),
        "weather_adjusted_total": sum(r["extra_kwh_vs_last_year"] for r in metrics if r["meter"] == m) / total_use[m]}
        for m in config.METERS},
    "odd_area_or_unit": [r["building_id"] + "/" + r["meter"] for r in metrics
                         if not 0.1 <= r["kwh_per_sqm"] / r["peer_median"] <= 10],
    "night_share_top": [{"building": r["building_id"], "night_share": round(r["night_share"], 3)} for r in
                        sorted(elec, key=lambda r: -r["night_share"])[:5]],
    "slow_changes": [slow_change(r) for r in slow[:3]], "slow_change_count": len(slow),
    "use_2017_kwh": total_use,
    "events": {"boosting": len(events), "stepwise": {m: sum(e["meter"] == m for e in stepwise) for m in config.METERS}},
    "longest_electric_events": [{k: tidy(v) for k, v in e.items()} for e in stepwise if e["meter"] == "electricity"][:8],
}
write_json("summary.json", summary)
con.close()
print("写好了：metrics_2017.csv、alarm_events*.csv、cases.json、page_data.json、summary.json")
