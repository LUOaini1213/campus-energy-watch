# 园区用能监控

**做了什么。** 给一个有 {{n_buildings}} 栋楼的大学园区搭了一套用能监控：先检查电表、冷冻水表、热力表的读数能不能用，再定一组指标，每天报出用得不对劲的楼，排好先去哪一栋，最后用 SQL 一步步查清是哪种表、哪几个钟点变了。数据是公开的真实读数（2016 和 2017 两年，每小时一个）。

**得到什么。** 把误报定死在平均每栋楼每周 {{budget}} 次，看最后四个月里插入的 {{n_cases}} 个假故障能找出几成：最简单的规则（过去 4 周同一个星期几的中位数）找出 {{rule1_recall}}，梯度提升树找出 {{tree_recall}}。树找得多，可是搬到新的月份，误报涨到额度的 {{tree_fa_times}} 倍（多出来的主要在热力表），按事先定好的标准没过线，所以选了规则。规则也只在电表上站得住：找出 {{rule1_elec}}，误报没有超；树在电表上只多 {{gap_elec}}，区间包含 0，分不出高下。所以建议第一步只上电表。

**最大的局限。** 数据里没有真实的故障记录，“找出几成”说的是自己插进去的假故障，不是真故障。小毛病看不住：多用 10% 的电，规则只找得出 {{fs_10}}。坏久了也看不住：它拿最近 4 周当参照，坏上三四周就把坏的当成正常。冷冻水和热力的报警换季就走样，现在不能用来派人。

![看板](docs/img/page.png)

看板是一个网页，[在线看](https://luoaini1213.github.io/campus-energy-watch/)；也可以下载后双击 `docs/index.html` 打开，不用联网。

## 查出来的三件真事

**办公楼 Efren，空调夜里连着 {{ef_nights}} 晚没停。** 以前夜里冷冻水每小时用 {{ef_usual}} 千瓦时左右。2017 年 9 月 14 日下午 4 点，它先几乎停了约 {{ef_quiet_hours}} 个小时；15 日中午重新开起来，之后夜里平均每小时 {{ef_high}} 千瓦时，一直到 10 月 17 日。以前的 {{ef_past_nights}} 个夜晚里，超过平时两倍的只有 {{ef_twice}} 个，而且都只有一晚。前后各有一次停机，像是有人动过设备或设置，但数据不能证明。这栋楼每平方米的用能在 {{ef_peers}} 栋办公楼里排第 {{ef_rank}}（冷冻水，1 是最高），只看年度排名查不到它。

**可是真用起来，这件事不容易被看到。** 报警第 2 天就响了，但那两周全园天气转热，另有 {{ef_others}} 栋楼的冷冻水表也报过警。三种表折成钱排，它到 {{ef_top5_all}}才进前 5；只看电表，到 {{ef_top5_elec}}才进前 5。只看电表、而且先看报了警的，它第 2 天就在前 5。所以名单不能只按多用多少排，报了警的要单独列出来。

**会议中心 Beau，六天多用 {{be_extra}} 度电，但多半不是浪费。** 三种表一起涨，可是过去 {{be_past}} 天里有 {{be_same}} 天也这么高，分成 {{be_times}} 次，最长连着 {{be_longest}} 天。更像是有人用。要先看活动日程，再决定派不派人。

**教学楼 Lydia，每天多用三成多电，一直没下来。** 2017 年 3 月底起，每天用电从 {{ly_before}} 度涨到 {{ly_after}} 度，半夜也一样涨。报警响了 {{ly_alarm}} 天就停了，因为它拿最近 4 周当参照，坏久了就当成正常。是和去年同期比，才看出它到年底都没下来。

Efren 是按事先写好的挑选办法排第一的。Beau 排第二，Lydia 是从年度指标里看到的，这两件是看过之后加进来的。怎么一步步查的，见 [docs/cases.md](docs/cases.md)。

## 四种算法的比较

四种算法只在“本来该用多少”怎么算上不同，打分和报警的办法完全一样：

- **规则一**：过去 4 周同一个星期几的中位数。比如今天周二，就拿前四个周二，取中间那个数。
- **规则二**：规则一再乘上当天全园的共同变化。大家都多用两成，多半是天热。
- **线性回归**：每块表一条公式，用气温、星期几、是否假日来算。
- **梯度提升树**：很多棵小决策树接力，每一棵补前面的误差。它拿到了规则手里的全部信息。

报警：今天的差比平时的波动大很多，而且连着两天都这样，才报。

误报都调到每栋楼每周 {{budget}} 次时（公平比较）：

| | 全部 | 电 | 冷冻水 | 热力 | 多用 10% | 多用 20% | 多用 40% |
|---|---|---|---|---|---|---|---|
{{table_equal}}

另外补了两样对照（AI 助手复核时加的，不参加上面的挑选）：

- **更省事的报法**：不管这块表平时波动大不大，只看比规则一的预期多了百分之几，连着两天就报。电表上只找出 {{percent_elec}}，比规则一的 {{rule1_elec}} 少。所以“除以平时的波动”这一步值得做。
- **每种表各挑一种简单算法**：按调参期的成绩，{{mix_picked}}，合起来找出 {{mix_recall}}。树只比它多 {{gap_mix}}（区间 {{gap_mix_range}}），分不出高下；它自己的实际误报也超了（{{mix_fa}} 次）。上面树领先规则一的 {{gap_tree}}，大半来自“所有表只准用同一种算法”。

真正使用时，报警线只能用以前的数据定，搬到后面四个月会走样：

| | 找出几成 | 每栋楼每周实际误报 | 其中电 | 冷冻水 | 热力 |
|---|---|---|---|---|---|
{{table_carried}}

事先定的标准：比最简单的多找出 5 个百分点以上、95% 区间不含 0、实际误报不超过额度的 2 倍，三条都满足才换成更复杂的。下面写的区间，把楼和星期两边一起重抽，因为同一栋楼、同一个星期的假故障互相有关，不能当成各不相干的几千次试验。

- **树**多找出 {{gap_tree}}（区间 {{gap_tree_range}}），但实际误报 {{tree_fa}} 次，超过 2 倍，没过线。超出来的主要在热力：{{tree_fa_heat}} 次，分给每种表的额度是 {{quota}} 次；电表 {{tree_fa_elec}} 次，冷冻水 {{tree_fa_cool}} 次。
- **线性回归**多 {{gap_reg}}，实际误报 {{reg_fa}} 次，也没过线。**规则二**只多 {{gap_rule2}}，没过线。
- **规则一自己的误报也超了**（{{r1_fa}} 次）。它留下来只是因为最简单。超出来的全在冷冻水和热力；电表是 {{r1_elec_fa}} 次，没有超过分给它的 {{quota}} 次。这就是“第一步只上电表”的理由。
- 电表上，树只比规则一多 {{gap_elec}}（区间 {{gap_elec_range}}），不到 5 个，区间还包含 0。冷冻水上树多 {{gap_cool}}（区间 {{gap_cool_range}}），误报也没有超，值得以后用新数据再试；规则二在冷冻水上也比规则一多 {{gap_cool_rule2}}，不用训练，可以先试它。
- 只上电表的话，可以把整份额度都给电表。设计稿里另算过放宽一档的报警线：电表实际误报每栋楼每周 {{loose_fa}} 次，仍在 {{budget}} 以内，能找出 {{loose_recall}}。
- **“只上电表”是看过这些结果以后才提的**，不是事先定的，还需要新的数据再验证一次。
- “连着两天才报”这条规矩，好处和换算法差不多大。调参期里，规则一加上它从 {{one_rule1}} 升到 {{two_rule1}}，树从 {{one_tree}} 升到 {{two_tree}}，各多 {{two_gain}} 和 {{two_gain_tree}} 个百分点；把规则一换成树，多 {{swap_gain}} 到 {{swap_gain_two}} 个。加一条规矩比换算法省事得多。

## 这个结论稳不稳

不完全稳，要说清楚。原计划留出期只跑一次。第一次跑，按同一套标准**选中的是树**：找出 {{run1_tree}}，实际误报 {{run1_tree_fa}} 次。

后来发现结果没法逐位重算：数据库多线程求平均，最后几位小数每次不同。把日用量改成留 4 位小数、从头再跑，树在调参时从“看近 28 天”换成了“看近 56 天”，查全几乎没变（{{tree_recall}}），误报却变成 {{tree_fa}} 次，于是没过线。

同一份数据上，树要是仍然看近 28 天，找出 {{tree28_recall}}，实际误报 {{tree28_fa}} 次，就过线了（两个选项在调参期差 {{tie_now}}）。差别主要在热力表的误报：{{tree28_fa_heat}} 次对 {{tree_fa_heat}} 次。

合起来能说的是：树多找出 8 个百分点左右，几次都一样；过不过线，全看一个差不多打平的选择，靠不住。另外三种算法两次的数完全相同。电表上，两种窗口的树都没有比规则一多出 5 个百分点。所以选规则一，也把第一次的结果留着（`results/holdout_first_run.json`）。

## 先查哪几栋

随机抽一个星期，让 15 栋楼各有一块表出假故障，重复 500 次，看前 5 栋盖住了多少插进去的浪费（只看电表的那一列，有些轮抽到电表断数的星期，剩 {{rank_rounds}} 轮，来自 {{rank_weeks}} 个不同的星期）：

| 怎么排 | 三种表都算，折成钱 | 只看电表，按度数 |
|---|---|---|
{{table_rank}}

按估计多用的量排，比按总用能排好很多（只看电表时差值的区间是 {{fs_gap_usage}} 个百分点，按星期重抽）。**但功劳不在规则一：直接用这周减前四周的平均，一样好，小学算术就能做。**

**上面说的都是故障刚开始的那一周。** 同样的抽签，换成已经坏了一阵子才来查（只看电表）：

| 坏了多久才查 | 按估计多用的量 | 这周减前四周平均 | 这周减上周 | 按总用电量 |
|---|---|---|---|---|
{{table_age}}

坏了三周，按估计多用的量排就和按总用电量排差不多；坏了四周以上，还不如按总用电量排。原因是参照用的就是最近 4 周，坏的日子混进去了。所以这份名单只能用来抓刚出的毛病，每周都要看；老毛病要靠和去年同期比。

三种表折成钱时，冷和热的单价是假设。单价减半、加倍，或者冷冻水读数其实大了 3.5 倍，按估计浪费排都还是 {{rank_low}} 到 {{rank_high}}，按总用能排是 {{usage_low}} 到 {{usage_high}}，比按总用能好的结论不变。

## 数据里发现的问题

- 五个候选站点按事先写好的规则选，选中 Bull：{{three_meter}} 栋楼三种表齐全，{{n_buildings}} 栋坏小时不超过 5%。
- 有 {{down_days}} 天全园 {{n_buildings}} 块电表同时没数或为 0。这是采集断了，不是楼停电。这些天不算用能，也不报警。
- **冷冻水和蒸汽的单位可疑。** 冷冻水每平方米一年 {{cool_med}} 千瓦时，是电的 {{cool_times}} 倍；蒸汽只有 {{heat_med}}，同一数据集里别的站点在 {{steam_low}} 到 {{steam_high}} 之间。没有办法核实，所以这两种表只跟自己的过去比，不和电相加。
- 同一数据集里另一个站点 Eagle 的冷冻水每平方米一年约 {{eagle_cool}} 万千瓦时，不可能是真的。只看楼数和缺数选站点会漏掉这种错。
- 用的是原始版读数。作者整理过的清洗版已经删过离群值，等于先删掉了要找的东西。

## 文件在哪

| 位置 | 内容 |
|---|---|
| [docs/design.md](docs/design.md) | 设计稿：看数据之前写的规则、什么算失败、后来改了什么 |
| [docs/metrics.md](docs/metrics.md) | 指标口径和拆解图 |
| [docs/manager-one-page.md](docs/manager-one-page.md) | 给物业经理的一页结论 |
| [docs/product-brief.md](docs/product-brief.md) | 一页数据产品需求 |
| [docs/cases.md](docs/cases.md) | 两件真事的逐步拆解 |
| `sql/` | 12 条核心查询，另有 6 条查案例用的小查询 |
| `energywatch/` | Python 代码：读数据、打分、插假故障、评估 |
| `results/` | 全部结果，说明里的数都从这里写进来 |

## 怎么运行

需要 Python 3.12，约 1 GB 磁盘。

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Linux 和 Mac 用 .venv/bin/python
python scripts/run_all.py      # 下载约 344 MB，核对校验码，重算全部结果，大约一刻钟到二十分钟（4 核笔记本）
python -m pytest               # 测试，不需要下载数据
python scripts/mutation_check.py   # 故意改坏代码，看测试会不会变红
python scripts/sql.py "SELECT * FROM building LIMIT 5"   # 直接查数据库
```

留出的最后四个月一共看过 {{holdout_runs}} 次，每次为什么看，记在 `results/holdout_log.json`，最后一次是复核时补对照。`run_all.py` 重算时只核对结果和存档是否一样。

测试 {{n_tests}} 项。改坏代码 {{mut_total}} 处，{{mut_caught}} 处被测试发现。

## 没做到的

- 设计稿事先写好四条“失败”，成立了三条：最好的算法对 20% 大小的假故障也找不到一半（{{best_20}}）；报警线搬到新月份，三种表合起来误报超过额度的 2 倍；复杂算法没过线，只能用规则。没有成立的一条是排先后：故障刚开始时，按估计多用的量排确实比按总用能好；坏了三周以后就不成立了。
- 没有真实故障记录，没有现场核实过任何一件报警。
- 只看了一个气候炎热的站点。换到冷的地方，结果可能不一样。
- 假故障是在真实读数上加一个固定的量，真故障没有这么整齐。
- 树和线性回归每月重训时没有把假故障放进训练数据，对它们略有利。只看窗口不跨月的案例，树找出 {{om_tree}}，规则一 {{om_rule1}}，方向不变。
- 树对很小的变化敏感。这个设置下没有随机抽样，换随机种子结果一个数都不变，所以多训几个种子没有用；要稳，得每次抽一部分数据训练、再取平均，还没有做。
- “本来该用多少”用最近 4 周算，坏上几周就会被当成正常。Efren 坏了 {{ef_nights}} 天，报警只响到第 {{ef_alarm_span}} 天；Lydia 多用了九个月，报警只响了 {{ly_alarm}} 天。把参照冻住、等人处理完再放开，也许能解决，还没有做试验。

## 许可和来源

代码是 MIT 许可。数据来自 Building Data Genome Project 2：Miller, C. 等，*Scientific Data* 7, 368（2020），<https://doi.org/10.1038/s41597-020-00712-x>，[Zenodo 3887306](https://zenodo.org/records/3887306)。Zenodo 页面写的是 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，它的 GitHub 仓库里的许可文件写的是 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。两处不一致，所以按更严的办：原始数据不放进本仓；`results/` 和网页里由数据算出来的部分按 CC BY-SA 4.0 放出。改动：选了一个站点，去掉坏读数，按天汇总。

电价和气价来自美国能源信息署 2017 年全美商业平均价，见 [设计稿第 8 节](docs/design.md)。

这是 Wenjie Luo 的个人学习项目，写代码和文字时用了 AI 编程工具。

## In English

A monitoring project for a real university campus ({{n_buildings}} buildings, hourly electricity, chilled water and steam, 2016–2017, Building Data Genome Project 2). It checks meter data, defines energy metrics in DuckDB SQL, raises daily alarms, ranks which buildings to visit first, and traces two real events hour by hour.

With false alarms fixed at {{budget}} per building per week, a same-weekday median rule found {{rule1_recall}} of {{n_cases}} synthetic faults injected into a held-out four-month period, against {{tree_recall}} for gradient boosting. When its threshold was carried into the new months, boosting raised {{tree_fa_times}} times the allowed false alarms and failed the pre-set gate, so the simple rule was kept. The rule itself holds up only on electricity ({{rule1_elec}} found, false alarms within budget), so the suggested first release covers electricity only. On electricity the two are statistically indistinguishable. In the week a fault starts, visiting the top five buildings by estimated excess covers {{fs_waste}} of injected electricity waste, against {{fs_usage}} when visiting the biggest users; simply subtracting the four-week average does as well ({{fs_mean4}}), and the advantage is gone once a fault is three weeks old ({{age3_waste}}).

There are no real fault labels: detection rates refer to injected faults, not real ones.
