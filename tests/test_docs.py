"""说明、文档、网页：数和 results/ 一样，链接有效，网页不联网。"""
import json
import re

import pytest

from energywatch import config
from energywatch.render import DOCS, render, values


@pytest.fixture(scope="module")
def v():
    return values()


@pytest.mark.parametrize("template,target", DOCS.items())
def test_documents_match_results(v, template, target):
    text = (config.ROOT / target).read_text(encoding="utf-8")
    assert text == render(template, v), f"{target} 过期了，跑一遍 scripts/render_docs.py"
    assert "{{" not in text and "| ?" not in text


def test_headline_numbers_can_be_recounted_from_the_case_list(v):
    import csv
    rows = list(csv.DictReader(open(config.RESULTS / "holdout_cases.csv", encoding="utf-8")))
    assert v["n_cases"] == f"{len(rows):,}"
    assert v["n_tests"] > 40 and v["mut_total"] >= 12, "先跑一遍 scripts/mutation_check.py"
    for key, col in (("rule1_recall", "rule1_equal"), ("tree_recall", "boosting_equal")):
        assert v[key] == f"{sum(int(r[col]) > 0 for r in rows) / len(rows) * 100:.1f}%"
    elec = [r for r in rows if r["meter"] == "electricity"]
    assert v["rule1_elec"] == f"{sum(int(r['rule1_equal']) > 0 for r in elec) / len(elec) * 100:.1f}%"


def test_chosen_method_follows_the_written_rule():
    from energywatch.evaluate import METHODS, choose
    hold = json.loads((config.RESULTS / "holdout.json").read_text(encoding="utf-8"))
    fa = {m: hold["methods"][m]["carried"][str(config.BUDGET)]["false_alarms"]["total"] for m in METHODS}
    gaps = {(s["to"], s["from"]): s for s in hold["steps"]}
    assert choose(gaps, fa)[0] == hold["chosen"]


def test_local_links_exist():
    for target in DOCS.values():
        path = config.ROOT / target
        for link in re.findall(r"\]\(([^)#]+)\)|(?:src|href)=\"([^\"#]+)\"", path.read_text(encoding="utf-8")):
            link = link[0] or link[1]
            if not link.startswith("http"):
                assert (path.parent / link).exists(), f"{target} 里的 {link} 不存在"


def test_page_loads_nothing_from_the_network():
    html = (config.ROOT / "docs/index.html").read_text(encoding="utf-8")
    assert not re.search(r"<(script|link|img|iframe)[^>]+(src|href)=", html)
    assert "@import" not in html and "fetch(" not in html and "url(" not in html
    assert 'name="viewport"' in html and "prefers-color-scheme" in html


def test_page_numbers_match_the_event_list():
    import csv
    page = json.loads((config.RESULTS / "page_data.json").read_text(encoding="utf-8"))
    events = list(csv.DictReader(open(config.RESULTS / "alarm_events.csv", encoding="utf-8")))
    shown = sum(len(m["alarm"]) for b in page["buildings"] for m in b["meters"].values())
    assert shown == sum(int(e["alarm_days"]) for e in events)
    assert len(page["days"]) == 122 and all(len(m["use"]) == 122 for b in page["buildings"] for m in b["meters"].values())


def test_core_queries_stay_at_twelve():
    core = sorted(p.name for p in config.SQL.glob("*.sql"))
    assert [n[:2] for n in core] == [f"{i:02d}" for i in range(1, 13)]
    for p in config.SQL.rglob("*.sql"):
        assert p.read_text(encoding="utf-8").startswith("--"), f"{p.name} 开头要有一句话说明"


def test_words_follow_the_numbers():
    """说明里有些话是下结论的文字，数变了文字不会自己变。这里逐条核对它们还站得住。"""
    get = lambda n: json.loads((config.RESULTS / n).read_text(encoding="utf-8"))  # noqa: E731
    hold, rank, tune, summary = get("holdout.json"), get("holdout_ranking.json"), get("tuning.json"), get("summary.json")
    limit, quota = 2 * config.BUDGET, config.BUDGET / 3
    fa = hold["methods"]["boosting"]["carried"][str(config.BUDGET)]["false_alarms"]
    assert fa["total"] > limit and fa["heat"] > 2 * quota > max(fa["electricity"], fa["chilledwater"]), "树的误报主要超在热力"
    elec = summary["tree_minus_rule1_by_meter"]["electricity"]
    assert elec["gap"] < 0.05 and elec["wide_low"] < 0 < elec["wide_high"], "电表上分不出高下"
    mix = hold["also"]["mix"]
    assert mix["boosting_minus_mix"]["wide_low"] < 0 and mix["false_alarms"]["total"] > limit
    assert mix["boosting_minus_mix"]["gap"] < hold["steps"][-1]["gap"] / 2, "领先的大半来自只准用同一种算法"
    other = hold["also"]["boosting_28"]
    assert other["false_alarms"]["total"] <= limit and other["recall"] - hold["methods"]["rule1"]["equal"]["0.2"]["recall"]["all"]["recall"] >= 0.05
    best = {(m, h): max(t["recall"] for t in tune["methods"][m]["tried"] if (t["options"]["hold"] == 2) == h and t["options"]["hold"] < 3)
            for m in ("rule1", "boosting") for h in (False, True)}
    two, swap = best["rule1", True] - best["rule1", False], best["boosting", False] - best["rule1", False]
    assert abs(two - swap) < 0.02, "连着两天才报，和换算法，好处差不多大"
    first, ages = rank["electricity_only"], rank["electricity_already_weeks"]
    assert first["waste_minus_usage"]["low"] > 0.1 and abs(first["at5"]["waste"] - first["at5"]["mean4"]) < 0.02
    assert abs(ages["3"]["waste"] - ages["3"]["usage"]) < 0.05 and all(ages[k]["waste"] < ages[k]["usage"] for k in "456")
