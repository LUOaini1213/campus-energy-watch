"""生成 README、docs/ 里的文档和网页，还有指标拆解图。"""
import _path  # noqa: F401

from energywatch import config
from energywatch.render import DOCS, render, values

v = values()
for template, target in DOCS.items():
    (config.ROOT / target).write_text(render(template, v), encoding="utf-8", newline="\n")
    print("写好", target)

# 指标怎么拆
COL = [("一年用了多少能", ["每栋楼相加：", "面积 × 每平方米用能"]), None, None]
ROWS = [("用得多不多", "每平方米用能", "同类楼排名"), ("什么时候用的", "夜间底数占比", "周末和工作日之比"),
        ("是不是天气", "同样气温的日子比", "拉平天气后的变化"), ("今天对不对", "本来该用多少、分数", "连着两天超线就报警"),
        ("先查谁", "最近 7 天多用多少", "乘单价，按楼相加")]
box = lambda x, y, w, h, c: f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="6" fill="{c}" stroke="#c9d6e6"/>'  # noqa: E731
text = lambda x, y, s, b=False: (f'<text x="{x}" y="{y}" text-anchor="middle" font-size="15" fill="#191919"'  # noqa: E731
                                 f'{" font-weight=\"600\"" if b else ""}>{s}</text>')
H = 64
parts = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 352" role="img" aria-label="指标怎么拆" '
         'font-family="system-ui,Microsoft YaHei,PingFang SC,sans-serif">', '<rect width="900" height="352" rx="10" fill="#ffffff"/>',
         box(16, 126, 196, 100, "#e8f1fc"), text(114, 162, COL[0][0], True), text(114, 186, COL[0][1][0]), text(114, 208, COL[0][1][1])]
for i, (q, a, b) in enumerate(ROWS):
    y = 16 + i * H
    mid = y + 24
    parts.append(f'<path d="M212 176H236V{mid}H260M424 {mid}H452M668 {mid}H692" fill="none" stroke="#9aa7b5"/>')
    parts += [box(260, y, 164, 48, "#ffffff"), text(342, mid + 5, q, True), box(452, y, 216, 48, "#ffffff"),
              text(560, mid + 5, a), box(692, y, 192, 48, "#ffffff"), text(788, mid + 5, b)]
(config.ROOT / "docs/img/metric-tree.svg").write_text("\n".join(parts + ["</svg>"]) + "\n", encoding="utf-8", newline="\n")
