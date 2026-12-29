"""把 results/ 里的数填进 templates/，生成说明、文档和网页。说明里的数都从这里来，不手写。"""
import csv
import json
import re

from . import config

DOCS = {"README.md": "README.md", "metrics.md": "docs/metrics.md", "manager-one-page.md": "docs/manager-one-page.md",
        "product-brief.md": "docs/product-brief.md", "cases.md": "docs/cases.md", "page.html": "docs/index.html"}
SHORT = {"rule1": "规则一", "rule2": "规则二", "regression": "线性回归", "boosting": "梯度提升树"}


def load(name):
    return json.loads((config.RESULTS / name).read_text(encoding="utf-8"))


def pct(v, digits=1):
    return f"{v * 100:.{digits}f}%"


def pp(v):
    return f"{v * 100:.1f} 个百分点"


def between(g):
    """区间一律用宽的那种：楼和星期两边一起重抽。"""
    low, high = ((g["wide_low"], g["wide_high"]) if "wide_low" in g else (g["low"], g["high"]))
    return f"{low * 100:.1f} 到 {high * 100:.1f}"


def num(v):
    return f"{round(v):,}"


def share(row, meter):
    return next(r for r in row if r["meter"] == meter)


def values():
    hold, rank, run1 = load("holdout.json"), load("holdout_ranking.json"), load("holdout_first_run.json")
    first = rank["electricity_only"]
    tune, health, summary = load("tuning.json"), load("data_health.json"), load("summary.json")
    efren, beau = load("cases.json")["cases"]
    q = str(config.BUDGET)
    M = hold["methods"]
    eq = {m: M[m]["equal"][q]["recall"] for m in M}
    used = {m: M[m]["carried"][q] for m in M}
    gap = {s["to"]: s for s in hold["steps"]}
    elec = summary["tree_minus_rule1_by_meter"]["electricity"]
    med = summary["medians_2017"]
    ef_eui = next(r for r in csv.DictReader(open(config.RESULTS / "metrics_2017.csv", encoding="utf-8"))
                  if r["building_id"] == efren["building"]["building_id"] and r["meter"] == "chilledwater")
    also = hold["also"]
    tuned = {}
    for m, x in tune["methods"].items():   # (算法, 离差窗口, 连着几天) 在调参期最好查全多少
        for t in x["tried"]:
            k = (m, t["options"]["width"], t["options"]["hold"])
            tuned[k] = max(tuned.get(k, 0), t["recall"])
    v = {
        "n_buildings": health["kept_buildings"], "three_meter": health["three_meter_buildings"], "budget": config.BUDGET,
        "double_budget": 2 * config.BUDGET, "n_cases": num(hold["cases"]),
        "tree_recall": pct(eq["boosting"]["all"]["recall"]), "rule1_recall": pct(eq["rule1"]["all"]["recall"]),
        "tree_elec": pct(elec["boosting"]), "rule1_elec": pct(elec["rule1"]),
        "heat_best": pct(max(e["by_meter"]["heat"]["recall"] for e in eq.values())),
        "gap_tree": pp(gap["boosting"]["gap"]), "gap_tree_range": between(gap["boosting"]),
        "tree_fa_elec": f"{used['boosting']['false_alarms']['electricity']:.2f}",
        "tree_fa_cool": f"{used['boosting']['false_alarms']['chilledwater']:.2f}",
        "tree_fa_heat": f"{used['boosting']['false_alarms']['heat']:.2f}",
        "gap_rule2": pp(gap["rule2"]["gap"]), "gap_reg": pp(gap["regression"]["gap"]),
        "reg_fa": f"{gap['regression']['realised_false_alarms']:.2f}", "tree_fa": f"{gap['boosting']['realised_false_alarms']:.2f}",
        "tree_fa_times": f"{gap['boosting']['realised_false_alarms'] / config.BUDGET:.1f}",
        "r1_fa": f"{used['rule1']['false_alarms']['total']:.2f}", "quota": f"{config.BUDGET / 3:.2f}",
        "r1_cool_times": f"{used['rule1']['false_alarms']['chilledwater'] / (config.BUDGET / 3):.1f}",
        "gap_cool": pp(summary["tree_minus_rule1_by_meter"]["chilledwater"]["gap"]),
        "run1_tree": pct(run1["methods"]["boosting"]["equal_recall"]),
        "run1_tree_fa": f"{run1['methods']['boosting']['carried_false_alarms']:.2f}",
        "tie_first": pp(abs(run1["boosting_tried"][0]["recall"] - run1["boosting_tried"][1]["recall"])),
        "gap_elec": pp(elec["gap"]), "gap_elec_range": between(elec),
        "gap_cool_range": between(summary["tree_minus_rule1_by_meter"]["chilledwater"]),
        "gap_cool_rule2": pp(summary["rule2_minus_rule1_by_meter"]["chilledwater"]["gap"]),
        "gap_elec_rule2": pp(-summary["rule2_minus_rule1_by_meter"]["electricity"]["gap"]),
        "om_tree": pct(M["boosting"]["recall_when_window_in_one_month"]),
        "om_rule1": pct(M["rule1"]["recall_when_window_in_one_month"]),
        "fs_waste": pct(first["at5"]["waste"]), "fs_usage": pct(first["at5"]["usage"]), "rank_rounds": first["rounds"],
        "fs_10": pct(summary["electricity_rule1"]["by_size"]["0.1"], 0),
        "fs_20": pct(summary["electricity_rule1"]["by_size"]["0.2"], 0),
        "fs_40": pct(summary["electricity_rule1"]["by_size"]["0.4"], 0),
        "r1_elec_fa": f"{used['rule1']['false_alarms']['electricity']:.2f}",
        "r1_heat_fa": f"{used['rule1']['false_alarms']['heat']:.2f}",
        "r1_elec_used": pct(used["rule1"]["recall"]["by_meter"]["electricity"]["recall"]),
        "loose_fa": f"{M['rule1']['carried']['0.5']['false_alarms']['electricity']:.2f}",
        "loose_recall": pct(M["rule1"]["carried"]["0.5"]["recall"]["by_meter"]["electricity"]["recall"]),
        "events_per_week": f"{summary['events']['electricity'] / 122 * 7:.0f}",
        "down_days": len(health["days_all_electric_meters_down"]),
        "elec_med": f"{med['electricity']['kwh_per_sqm']:.0f}", "cool_med": f"{med['chilledwater']['kwh_per_sqm']:.0f}",
        "heat_med": f"{med['heat']['kwh_per_sqm']:.0f}",
        "cool_times": f"{med['chilledwater']['kwh_per_sqm'] / med['electricity']['kwh_per_sqm']:.0f}",
        "night_med": f"{med['electricity']['night_share']:.2f}", "weekend_med": f"{med['electricity']['weekend_ratio']:.2f}",
        "change_med": pct(med["electricity"]["weather_adjusted_change"]),
        "fs_mean4": pct(first["at5"]["mean4"]), "fs_last_week": pct(first["at5"]["last_week"]),
        "fs_alarm": pct(first["at5"]["alarm_waste"]), "rank_weeks": first["weeks"],
        "fs_gap_usage": between(first["waste_minus_usage"]),
        "percent_elec": pct(also["percent"]["by_meter"]["electricity"]), "percent_all": pct(also["percent"]["recall"]),
        "mix_picked": "，".join("和".join(config.METER_CN[k] for k in config.METERS if also["mix"]["picked"][k] == m) + "用" + SHORT[m]
                               for m in dict.fromkeys(also["mix"]["picked"].values())),
        "mix_recall": pct(also["mix"]["recall"]), "gap_mix": pp(also["mix"]["boosting_minus_mix"]["gap"]),
        "gap_mix_range": between(also["mix"]["boosting_minus_mix"]), "mix_fa": f"{also['mix']['false_alarms']['total']:.2f}",
        "tree28_recall": pct(also["boosting_28"]["recall"]), "tree28_fa": f"{also['boosting_28']['false_alarms']['total']:.2f}",
        "tree28_fa_heat": f"{also['boosting_28']['false_alarms']['heat']:.2f}",
        "tie_now": pp(abs(tuned["boosting", 56, 2] - tuned["boosting", 28, 2])),
        "holdout_runs": len(load("holdout_log.json")), "skipped": len(load("cases.json")["skipped_before_first"]),
    }
    # 「连着两天」这条规矩和换算法比，各多找出多少（调参期）
    best = {(m, two): max(r for (k, _, h), r in tuned.items() if k == m and (h == 2) == two and h < 3)
            for m in ("rule1", "boosting") for two in (False, True)}
    v.update({"one_rule1": pct(best["rule1", False]), "two_rule1": pct(best["rule1", True]),
              "one_tree": pct(best["boosting", False]), "two_tree": pct(best["boosting", True]),
              "two_gain": f"{(best['rule1', True] - best['rule1', False]) * 100:.1f}",
              "two_gain_tree": f"{(best['boosting', True] - best['boosting', False]) * 100:.1f}",
              "swap_gain": f"{(best['boosting', False] - best['rule1', False]) * 100:.1f}",
              "swap_gain_two": f"{(best['boosting', True] - best['rule1', True]) * 100:.1f}"})
    ages = {0: first["at5"]} | {int(k): x for k, x in rank["electricity_already_weeks"].items()}
    for k in (2, 3, 4):
        v[f"age{k}_waste"], v[f"age{k}_mean4"], v[f"age{k}_usage"] = (pct(ages[k][p]) for p in ("waste", "mean4", "usage"))
    v["table_age"] = "\n".join(f"| {'刚开始' if k == 0 else f'{k} 周'} | " + " | ".join(
        pct(ages[k][p]) for p in ("waste", "mean4", "last_week", "usage")) + " |" for k in sorted(ages))
    units = load("unit_check.json")
    steam = [x["median_kwh_per_sqm"] for s, x in units["steam"].items() if s != "Bull"]
    v.update({"steam_low": num(min(steam)), "steam_high": num(max(steam)),
              "eagle_cool": f"{units['chilledwater']['Eagle']['median_kwh_per_sqm'] / 1e4:.1f}",
              "best_20": pct(max(e["by_size"]["20%"]["recall"] for e in eq.values()))})
    w_all = [rank["money"]] + list(rank["price_checks"].values())
    for name, key in (("rank", "waste"), ("usage", "usage")):
        got = [x["at5"][key] for x in w_all]
        v[f"{name}_low"], v[f"{name}_high"] = pct(min(got)), pct(max(got))

    v["table_equal"] = "\n".join(
        f"| {SHORT[m]} | " + " | ".join(pct(x) for x in (
            eq[m]["all"]["recall"], *(eq[m]["by_meter"][k]["recall"] for k in config.METERS),
            *(eq[m]["by_size"][s]["recall"] for s in ("10%", "20%", "40%")))) + " |" for m in M)
    v["table_carried"] = "\n".join(
        f"| {SHORT[m]} | {pct(used[m]['recall']['all']['recall'])} | " + " | ".join(
            f"{used[m]['false_alarms'][k]:.2f}" for k in ("total", *config.METERS)) + " |" for m in M)
    names = [("waste", "按估计多用的量（规则一）"), ("mean4", "直接用这周减前四周的平均"), ("last_week", "直接用这周减上周"),
             ("alarm_waste", "先看报了警的，再按估计多用的量"), ("usage", "按总用能"),
             ("eui_gap", "按每平方米用能比同类高出多少 × 面积"), ("random", "随机"), ("oracle", "事先知道答案（上限）")]
    v["table_rank"] = "\n".join(f"| {cn} | {pct(rank['money']['at5'][k])} | {pct(first['at5'][k])} |" for k, cn in names)

    # 案例
    hour = lambda c, h: next(x for x in c["hours"] if x["hour_of_day"] == h and not x["off_day"])  # noqa: E731
    b_w, b_x = beau["which_meter"], beau["weather"]
    v.update({
        "be_extra": num(beau["event"]["extra_kwh"]), "be_extra_w": num(share(b_x, "electricity")["extra_kwh"]), "be_past": beau["history"]["past_days"],
        "be_same": beau["history"]["past_days_as_high"],
        "be_times": beau["history"]["past_times"], "be_longest": beau["history"]["longest_days"],
        "be_level": f"{beau['history']['level_day'] / beau['history']['usual_day']:.1f}",
        "be_s1_e": pct(share(b_w, "electricity")["extra_share"], 0), "be_s1_c": pct(share(b_w, "chilledwater")["extra_share"], 0),
        "be_s1_h": pct(share(b_w, "heat")["extra_share"], 0), "be_s2_e": pct(share(b_x, "electricity")["extra_share"], 0),
        "be_s3_campus": f"{share(beau['campus'], 'electricity')['campus_times']:.2f}",
        "be_s3_self": f"{share(beau['campus'], 'electricity')['this_building_times']:.2f}",
        "be_peak": num(max(x["more_kwh"] for x in beau["hours"] if not x["off_day"])),
    })
    e_x = efren["weather"]
    night_hours = [23, 0, 1, 2, 3, 4, 5]
    cool = {x["ts"]: x["kwh"] for k in ("around_start", "around_end") for x in efren[k] if x["meter"] == "chilledwater"}
    quiet = [x for t, x in sorted(cool.items()) if "2017-09-14 16" <= t < "2017-09-15 12"]   # 出事前停的那一段
    weekday_noon = hour(efren, 12)["before_kwh"]
    seen = {m: efren["place_in_list"][m] for m in ("all", "electricity")}
    top5 = {m: next(r["today"] for r in seen[m] if r["list_order"] <= 5) for m in seen}
    cn_day = lambda d: "{} 月 {} 日".format(*map(int, d.split("-")[1:]))  # noqa: E731
    v.update({
        "ef_nights": efren["first_last"]["nights"], "ef_usual": num(efren["first_last"]["usual_per_hour"]),
        "ef_high": num(efren["first_last"]["kwh_per_hour"]), "ef_rank": ef_eui["peer_rank"], "ef_peers": ef_eui["peers"],
        "ef_alarm_span": efren["event"]["span_days"],
        "ef_alarm_to": " {} 月 {} 日".format(*map(int, efren["event"]["to_day"].split("-")[1:])),
        "ef_cool_share": pct(share(e_x, "chilledwater")["extra_share"], 0), "ef_cool_kwh": num(share(e_x, "chilledwater")["extra_kwh"]),
        "ef_cool_usd": num(share(e_x, "chilledwater")["extra_kwh"] * config.USD_PER_KWH["chilledwater"]),
        "ef_heat_times": f"{1 + share(e_x, 'heat')['extra_share']:.1f}",
        "ef_elec_share": pct(share(e_x, "electricity")["extra_share"], 0), "ef_elec_kwh": num(share(e_x, "electricity")["extra_kwh"]),
        "ef_elec_usd": num(share(e_x, "electricity")["extra_kwh"] * config.USD_PER_KWH_ELEC),
        "ef_s3_campus": f"{share(efren['campus'], 'chilledwater')['campus_times']:.2f}", "ef_past": efren["history"]["past_days"],
        "ef_h_before": num(sum(hour(efren, h)["before_kwh"] for h in night_hours) / 7),
        "ef_h_during": num(sum(hour(efren, h)["during_kwh"] for h in night_hours) / 7),
        "ef_noon_before": num(hour(efren, 13)["before_kwh"]), "ef_noon_during": num(hour(efren, 13)["during_kwh"]),
        "ef_12": num(cool["2017-09-15 12:00:00"]), "ef_noon_usual": num(weekday_noon),
        "ef_quiet_hours": len(quiet), "ef_quiet": num(sum(quiet) / len(quiet)), "ef_quiet_max": num(max(quiet)),
        "ef_end_low": num(max(cool[f"2017-10-17 {h:02d}:00:00"] for h in (7, 8, 9))), "ef_end_23": num(cool["2017-10-17 23:00:00"]),
        "ef_twice": efren["history"]["past_nights_over_twice"], "ef_past_nights": efren["history"]["past_nights"],
        "ef_others": efren["others_alarmed"], "ef_top5_all": cn_day(top5["all"]), "ef_top5_elec": cn_day(top5["electricity"]),
        "ef_first_order": seen["electricity"][0]["list_order"], "ef_first_alarm_order": seen["electricity"][0]["alarm_first"],
        "ef_first_order_all": seen["all"][0]["list_order"],
    })
    for key, s in zip(("ly", "ch"), summary["slow_changes"]):
        v.update({f"{key}_before": num(s["before"]), f"{key}_after": num(s["after"]), f"{key}_change": pct(s["change"], 0),
                  f"{key}_kwh": num(s["extra_kwh"]), f"{key}_usd": num(s["extra_usd"]), f"{key}_alarm": s["alarm_days"]})

    # 网页
    page_cases = {
        "ef": {"from": efren["params"]["from"], "to": efren["params"]["to"],
               "days": [[d["d"], None if d["night_per_hour"] is None else round(d["night_per_hour"])] for d in efren["days"]],
               "before": [round(hour(efren, h)["before_kwh"]) for h in range(24)],
               "during": [round(hour(efren, h)["during_kwh"]) for h in range(24)]},
        "be": {"days": [[d["d"], d["kwh"] and round(d["kwh"]), d["expected"] and round(d["expected"]), bool(d["is_alarm"])]
                        for d in beau["days"]]},
        "ly": summary["slow_changes"][0]["monthly"],
        "recall": [{"name": config.METER_CN[k], "rows": [
            [SHORT[m], round(eq[m]["by_meter"][k]["recall"], 4), m == hold["chosen"]]
            for m in M]} for k in config.METERS],
        "cover": {k: first["curve"][k] for k in ("oracle", "waste", "usage", "random")},
        "age": {k: [round(ages[a][k], 4) for a in sorted(ages)] for k in ("waste", "mean4", "usage")},
    }
    compact = lambda o: json.dumps(o, ensure_ascii=False, separators=(",", ":"))  # noqa: E731
    v["PAGE"] = compact(load("page_data.json"))
    v["EXTRA"] = compact(page_cases)
    path = config.RESULTS / "mutation_check.json"
    got = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    v["mut_total"], v["mut_caught"], v["n_tests"] = (got.get(k, 0) for k in ("total", "caught", "tests"))
    return v


def render(template, v):
    text = (config.ROOT / "templates" / template).read_text(encoding="utf-8")
    text = text.replace("/*PAGE_DATA*/null", v["PAGE"]).replace("/*EXTRA*/null", v["EXTRA"])

    def fill(m):
        if m.group(1) not in v:
            raise KeyError(f"{template} 里的 {m.group(1)} 没有对应的数")
        return str(v[m.group(1)])
    return re.sub(r"\{\{(\w+)\}\}", fill, text)
