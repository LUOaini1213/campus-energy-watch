"""故意改坏代码，看测试会不会变红。在临时目录里改，不动原来的文件。

    python scripts/mutation_check.py          # 跑完把结果写进 results/mutation_check.json
    python scripts/mutation_check.py --check  # 只核对：每一处都要被发现，数目和存档一致
"""
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MUTATIONS = [  # (文件, 原来的, 改坏的, 坏在哪, 先跑哪个测试)
    ("sql/01_hour_flag.sql", "s.run_hours >= 24", "s.run_hours > 24", "卡住要 25 小时才算", "test_quality"),
    ("sql/01_hour_flag.sql", "s.kwh = 0 AND s.meter = 'electricity'", "s.kwh = 0", "冷冻水为 0 也当坏数据", "test_quality"),
    ("sql/01_hour_flag.sql", "WHERE kwh > 0 AND ts < TIMESTAMP '2017-03-01'", "WHERE kwh > 0", "尖峰门槛偷看了后面的数", "test_quality"),
    ("sql/03_daily.sql", "u.good_hours >= 20 THEN u.kwh_day", "u.good_hours >= 18 THEN u.kwh_day", "缺太多小时也照算", "test_quality"),
    ("sql/03_daily.sql", "(flag = 'ok') * 24, 4)", "(flag = 'ok') * COUNT(*) FILTER (flag = 'ok'), 4)", "缺小时的天没有按 24 小时补齐", "test_quality"),
    ("sql/04_eui_rank.sql", "ORDER BY kwh_per_sqm DESC", "ORDER BY kwh_year DESC", "按总量排，没除面积", "test_metrics"),
    ("sql/05_night_weekend.sql", "SUM(kwh_night) / 6", "SUM(kwh_night) / 8", "夜间按 8 小时平均", "test_metrics"),
    ("sql/06_weather_change.sql", "USING (building_id, meter, temp_band, off_day)", "USING (building_id, meter, off_day)", "没按气温分档", "test_metrics"),
    ("sql/07_same_weekday.sql", "BETWEEN 4 PRECEDING AND 1 PRECEDING", "BETWEEN 4 PRECEDING AND CURRENT ROW", "预期值里混进了今天", "test_detect"),
    ("sql/08_campus_adjust.sql", "PARTITION BY meter, part, d), 1) AS expected", "PARTITION BY meter, part), 1) AS expected", "全园变化没按天算", "test_detect"),
    ("sql/09_alarm.sql", "0.03 * GREATEST", "0.3 * GREATEST", "离差下限放大十倍", "test_detect"),
    ("sql/09_alarm.sql", "THEN LEAST(score, score_yesterday) END", "THEN GREATEST(score, score_yesterday) END", "一天超线就报", "test_detect"),
    ("sql/10_alarm_events.sql", "ORDER BY d) <= 3", "ORDER BY d) <= 4", "空三天也并成一件", "test_detect"),
    ("sql/11_priority.sql", "SUM(GREATEST(w.extra_kwh, 0) * p.usd) ", "SUM(w.extra_kwh * p.usd) ", "少用的拿来抵多用的", "test_detect"),
    ("sql/case/2_weather.sql", "WHERE d < $from::DATE", "WHERE TRUE", "出事那几天也混进了参照", "test_cases"),
    ("sql/case/5_first_last.sql", "d - ROW_NUMBER() OVER (ORDER BY d)::INT AS block", "1 AS block", "不连续的日子也算一段", "test_cases"),
    ("energywatch/detect.py", "past[k - 1, :, 7 * k:] = y[:, :-7 * k]", "past[k - 1, :, 7 * k - 7:] = y[:, :y.shape[1] - 7 * k + 7]", "预期值里混进了今天", "test_detect"),
    ("energywatch/detect.py", "a[:, :-1]], axis=1)", "a[:, 1:]], axis=1)", "离差偷看了明天", "test_detect"),
    ("energywatch/detect.py", "return budget / len(config.METERS) / 7", "return budget / 7", "三种表没有平分额度", "test_detect"),
    ("energywatch/inject.py", "day, night = np.full(n, 8 * x), np.full(n, 6 * x)", "day, night = np.full(n, 24 * x), np.full(n, 6 * x)", "夜里没关按全天加", "test_inject"),
    ("energywatch/inject.py", "y_day[row, start - 28:start]", "y_day[row, start:start + 28]", "平时用量拿了出事之后的", "test_inject"),
    ("energywatch/evaluate.py", "& ~(clean_score[self.rows] > line)", "", "本来就在响的也算查到", "test_evaluate"),
    ("energywatch/evaluate.py", 'g["gap"] >= 0.05 and g["low"] > 0', 'g["gap"] > 0', "差一点点也换复杂算法", "test_evaluate"),
    ("energywatch/evaluate.py", "realised_total[m] <= 2 * config.BUDGET", "True", "误报压不住也照样换", "test_evaluate"),
    ("energywatch/rank.py", 'np.maximum(t["excess"], 0) * price', 't["excess"] * price', "少用的拿来抵多用的", "test_evaluate"),
    ("energywatch/config.py", "KWH_ELEC_PER_KWH_COOL = 0.25", "KWH_ELEC_PER_KWH_COOL = 1.0", "冷和电一个价", "test_metrics"),
    # 以下是复核时补的：原来的测试漏掉了其中大半
    ("energywatch/models.py", "train = slice(max(lo - 365, 0), lo)", "train = slice(max(lo - 365, 0), hi)", "线性回归训练时偷看了当月", "test_evaluate"),
    ("energywatch/models.py", "np.arange(warm, self.panel.col(a))", "np.arange(warm, y.shape[1])", "树训练时偷看了以后", "test_evaluate"),
    ("energywatch/evaluate.py", "for x in (building, week))", "for x in (np.arange(len(diff)), week))", "区间按案例抽，不按楼", "test_evaluate"),
    ("energywatch/evaluate.py", "wide.append((i @ total @ j) / (i @ count @ j))", "wide.append((i @ total.sum(1)) / (i @ count.sum(1)))", "宽区间没有抽星期", "test_evaluate"),
    ("energywatch/evaluate.py", "new[k, c.start:c.start + c.days]", "new[k, c.start:]", "故障结束以后的报警也算查到", "test_evaluate"),
    ("energywatch/evaluate.py", " & (np.arange(len(self.group)) != c.row)", "", "算全园变化时自己算了两遍", "test_evaluate"),
    ("energywatch/load.py", "HAVING COUNT(*) = 3", "HAVING COUNT(*) >= 1", "一种表合格就留下整栋楼", "test_load"),
    ("energywatch/load.py", "WHERE b.sqm > 0", "WHERE TRUE", "没有面积的楼也留", "test_load"),
    ("energywatch/load.py", ' and not (f == "hotwater" and c in has_steam)', "", "蒸汽和热水重复读进来", "test_load"),
    ("energywatch/load.py", "sum(v <= 0.05 for v in full.values())", "sum(v <= 0.10 for v in full.values())", "选站点的门槛放宽", "test_load"),
    ("energywatch/load.py", '[t["second"]]', '[t["first"]]', "读数一样的两栋楼留错了", "test_load"),
    ("energywatch/rank.py", "day[w - case.start:w - case.start + 7]", "day[:7]", "慢慢变差按第一周算", "test_evaluate"),
    ("energywatch/rank.py", "np.median(per_sqm[pick])", "np.max(per_sqm[pick])", "和同类最高的比，不和中位数比", "test_evaluate"),
    ("energywatch/rank.py", "np.unique(weeks, return_inverse=True)[1]", "np.arange(len(weeks))", "同一个星期的几轮当成各不相干", "test_evaluate"),
    ("energywatch/rank.py", "start=c.start - 7 * weeks, days", "start=c.start, days", "说坏了几周，其实刚坏", "test_evaluate"),
    ("energywatch/detect.py", "np.fmax(day_score, night_score)", "np.fmin(day_score, night_score)", "全天和夜间取了小的", "test_detect"),
    ("energywatch/arrays.py", "n = min(self.col(date(2017, 1, 1)), len(self.days))", "n = len(self.days)", "2016 年日均里混进了后面的数", "test_detect"),
    ("energywatch/pipeline.py", "expected_rule1 AS expected FROM rule2", "expected FROM rule2", "说是规则一，其实用了规则二", "test_detect"),
    ("energywatch/config.py", "TUNE_END = date(2017, 3, 1), date(2017, 8, 31)", "TUNE_END = date(2017, 3, 1), date(2017, 9, 30)", "调参期伸进了留出期", "test_detect"),
    ("sql/02_meter_health.sql", "COUNT(*) FILTER (flag <> 'ok') * 1.0", "COUNT(*) FILTER (flag = 'missing') * 1.0", "坏小时只数了缺的", "test_quality"),
    ("sql/03_daily.sql", "AVG(kwh) FILTER (flag = 'ok' AND hour(ts) < 6)", "AVG(kwh) FILTER (flag = 'ok' AND hour(ts) < 8)", "夜间算到了早上 8 点", "test_quality"),
    ("sql/09_alarm.sql", "n >= 14", "n >= 1", "历史只有一天也打分", "test_detect"),
    ("sql/11_priority.sql", "$day::DATE - 6", "$day::DATE - 13", "看了两周不是一周", "test_detect"),
    ("sql/12_case_hours.sql", " AND h.flag = 'ok'", "", "坏读数也平均进去", "test_cases"),
    ("sql/case/1_which_meter.sql", "AND kwh IS NOT NULL AND expected IS NOT NULL", "", "没读数的天当成少用", "test_cases"),
    ("sql/case/3_campus.sql", "WHERE r.part = 'day' AND", "WHERE", "全天和夜间混在一起平均", "test_cases"),
    ("sql/case/4_history.sql", "y.d < $from::DATE", "y.d <> $from::DATE", "出事以后的日子也算过去", "test_cases"),
    ("sql/case/6_place_in_list.sql", "ORDER BY alarmed DESC, waste_usd DESC", "ORDER BY waste_usd DESC, alarmed DESC", "先看报警的那种排法没有生效", "test_cases"),
]


def run(folder, target):
    args = [sys.executable, "-m", "pytest", "-x", "-p", "no:cacheprovider"] + ([f"tests/{target}.py"] if target else [])
    done = subprocess.run(args, cwd=folder, capture_output=True, text=True, encoding="utf-8", errors="replace")
    passed = re.search(r"(\d+) passed", done.stdout)
    return done.returncode, int(passed.group(1)) if passed else 0


def main():
    check = "--check" in sys.argv
    out = []
    with tempfile.TemporaryDirectory() as tmp:
        copy = Path(tmp) / "repo"
        shutil.copytree(ROOT, copy, ignore=shutil.ignore_patterns("data", ".git", "__pycache__", ".venv*", ".pytest_cache"))
        code, tests = run(copy, None)
        assert code == 0, "没改之前测试就不过"
        for file, good, bad, why, target in MUTATIONS:
            path = copy / file
            text = path.read_text(encoding="utf-8")
            assert text.count(good) == 1, f"{file} 里 {good!r} 出现了 {text.count(good)} 次"
            path.write_text(text.replace(good, bad), encoding="utf-8", newline="\n")
            caught = run(copy, target)[0] == 1 or run(copy, None)[0] == 1
            path.write_text(text, encoding="utf-8", newline="\n")
            out.append({"file": file, "what": why, "caught": caught})
            print("发现" if caught else "漏掉", file, why, flush=True)
    result = {"tests": tests, "total": len(out), "caught": sum(m["caught"] for m in out), "mutations": out}
    path = ROOT / "results" / "mutation_check.json"
    if check:
        assert json.loads(path.read_text(encoding="utf-8")) == result, "和存档不一样"
    else:
        path.write_text(json.dumps(result, ensure_ascii=False, indent=1) + "\n", encoding="utf-8", newline="\n")
    print(f"{result['caught']} / {result['total']}")
    sys.exit(0 if result["caught"] == result["total"] else 1)


if __name__ == "__main__":
    main()
