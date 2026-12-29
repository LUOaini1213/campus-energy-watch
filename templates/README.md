# 园区用能监控

**做了什么。** 给一个有 {{n_buildings}} 栋楼的大学园区搭了一套用能监控：先检查电表、冷冻水表、热力表的读数能不能用，再定一组指标，每天报出用得不对劲的楼，排好先去哪一栋，最后用 SQL 一步步查清是哪种表、哪几个钟点变了。数据是公开的真实读数（2016 和 2017 两年，每小时一个）。

**得到什么。** 平均每栋楼每周误报不超过 {{budget}} 次的前提下，按事先定好的标准，梯度提升树过线：最后四个月里插入的 {{n_cases}} 个假故障，它找出 {{tree_recall}}，最简单的规则找出 {{rule1_recall}}。拆开看，电表上两者没有分出高下（{{tree_elec}} 对 {{rule1_elec}}），好处全在冷冻水。所以建议第一步只上电表、用简单规则。每周只查 5 栋的话，按估计多用的电量排，能盖住 {{fs_waste}} 的浪费；按总用电量从大到小查，只有 {{fs_usage}}。

**最大的局限。** 数据里没有真实的故障记录，“找出几成”说的是自己插进去的假故障，不是真故障。小毛病看不住：多用 10% 的电，规则只找得出 {{fs_10}}。热力表上哪种办法都不行。

![看板](docs/img/page.png)

看板是一个网页，下载后双击 `docs/index.html` 就能打开，不用联网。

## 查出来的三件真事

**办公楼 Efren，空调夜里连着 {{ef_nights}} 晚没停。** 以前夜里冷冻水每小时用 {{ef_usual}} 千瓦时左右；2017 年 9 月 15 日中午起机器一直开着，夜里平均每小时 {{ef_high}} 千瓦时，10 月 18 日才恢复。报警在第 2 天就响了。数据能说明“从什么时候起、哪几个钟点、不是天气也不是全园都这样”，不能说明为什么。这栋楼每平方米的用能在 {{ef_peers}} 栋办公楼里排第 {{ef_rank}}（冷冻水，1 是最高），只看年度排名永远不会查到它。

**会议中心 Beau，六天多用 {{be_extra}} 度电，但多半不是浪费。** 三种表一起涨，可是过去 {{be_past}} 天里有 {{be_same}} 天也这么高。更像是有人用。要先看活动日程，再决定派不派人。

**教学楼 Lydia，每天多用三成多电，一直没下来。** 2017 年 3 月底起，每天用电从 {{ly_before}} 度涨到 {{ly_after}} 度，半夜也一样涨。报警响了 {{ly_alarm}} 天就停了，因为它拿最近 4 周当参照，坏久了就当成正常。是和去年同期比，才看出它到年底都没下来。

挑选办法事先写好了：按它排，Beau 第一，Efren 第二。Lydia 是从年度指标里看到的，不在挑选范围内。怎么一步步查的，见 [docs/cases.md](docs/cases.md)。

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

真正使用时，报警线只能用以前的数据定，搬到后面四个月会走样：

| | 找出几成 | 每栋楼每周实际误报 | 其中电 | 冷冻水 | 热力 |
|---|---|---|---|---|---|
{{table_carried}}

- 树比规则一多找出 {{gap_tree}}（95% 区间 {{gap_tree_low}} 到 {{gap_tree_high}}）。事先定的标准是多 5 个百分点以上、区间不含 0、实际误报不超过额度的 2 倍，它都满足。
- 规则二只多 {{gap_rule2}}，线性回归多 {{gap_reg}} 但实际误报 {{reg_fa}} 次，超过了 2 倍，都没过线。
- 电表上树比规则一多 {{gap_elec}}，区间 {{gap_elec_low}} 到 {{gap_elec_high}}，跨过 0，等于没分出高下。
- **“第一步只上电表、用规则一”是看过这些结果以后才提的**，不是事先定的，还需要新的数据再验证一次。
- 换一条“连着两天才报”的规矩，比换算法更管用：调参期里规则一从 {{first_rule1}} 升到 {{tuned_rule1}}，树从 {{first_tree}} 升到 {{tuned_tree}}。

## 先查哪几栋

随机抽一个星期，让 15 栋楼各有一块表出假故障，重复 500 次，看前 5 栋盖住了多少插进去的浪费：

| 怎么排 | 三种表都算，折成钱 | 只看电表，用规则一 |
|---|---|---|
{{table_rank}}

三种表折成钱时，冷和热的单价是假设。单价减半、加倍，或者冷冻水读数其实大了 3.5 倍，按估计浪费排都还是 {{rank_low}} 到 {{rank_high}}，按总用能排是 {{usage_low}} 到 {{usage_high}}，结论不变。

## 数据里发现的问题

- 五个候选站点按事先写好的规则选，选中 Bull：{{three_meter}} 栋楼三种表齐全，{{n_buildings}} 栋坏小时不超过 5%。
- 有 {{down_days}} 天全园 {{n_buildings}} 块电表同时没数或为 0。这是采集断了，不是楼停电。这些天不算用能，也不报警。
- **冷冻水和蒸汽的单位可疑。** 冷冻水每平方米一年 {{cool_med}} 千瓦时，是电的 {{cool_times}} 倍；蒸汽只有 {{heat_med}}，比同一数据集里别的站点低一个量级。没有办法核实，所以这两种表只跟自己的过去比，不和电相加。
- 同一数据集里另一个站点 Eagle 的冷冻水每平方米一年约 21.9 万千瓦时，不可能是真的。只看楼数和缺数选站点会漏掉这种错。
- 用的是原始版读数。作者整理过的清洗版已经删过离群值，等于先删掉了要找的东西。

## 文件在哪

| 位置 | 内容 |
|---|---|
| [docs/design.md](docs/design.md) | 设计稿：看数据之前写的规则、什么算失败、后来改了什么 |
| [docs/metrics.md](docs/metrics.md) | 指标口径和拆解图 |
| [docs/manager-one-page.md](docs/manager-one-page.md) | 给物业经理的一页结论 |
| [docs/product-brief.md](docs/product-brief.md) | 一页数据产品需求 |
| [docs/cases.md](docs/cases.md) | 两件真事的逐步拆解 |
| `sql/` | 12 条核心查询，另有 5 条查案例用的小查询 |
| `energywatch/` | Python 代码：读数据、打分、插假故障、评估 |
| `results/` | 全部结果，说明里的数都从这里写进来 |

## 怎么运行

需要 Python 3.12，约 1 GB 磁盘。

```bash
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Linux 和 Mac 用 .venv/bin/python
python scripts/run_all.py      # 下载约 344 MB，核对校验码，重算全部结果，约 10 分钟
python -m pytest               # 测试，不需要下载数据
python scripts/mutation_check.py   # 故意改坏代码，看测试会不会变红
python scripts/sql.py "SELECT * FROM building LIMIT 5"   # 直接查数据库
```

留出的最后四个月一共看过 {{holdout_runs}} 次，每次为什么看，记在 `results/holdout_log.json`。`run_all.py` 重算时只核对结果和存档是否一样。

测试 {{n_tests}} 项。改坏代码 {{mut_total}} 处，{{mut_caught}} 处被测试发现。

## 没做到的

- 没有真实故障记录，没有现场核实过任何一件报警。
- 只看了一个气候炎热的站点。换到冷的地方，结果可能不一样。
- 假故障是在真实读数上加一个固定的量，真故障没有这么整齐。
- 树模型每月重训时没有把假故障放进训练数据，对它略有利。只看窗口不跨月的案例，树找出 {{om_tree}}，规则一 {{om_rule1}}，方向不变。
- “本来该用多少”用最近 4 周算，坏上几周就会被当成正常。Efren 坏了 {{ef_nights}} 天，报警只响到第 {{ef_alarm_span}} 天；Lydia 多用了九个月，报警只响了 {{ly_alarm}} 天。把参照冻住、等人处理完再放开，也许能解决，还没有做试验。

## 许可和来源

代码是 MIT 许可。数据来自 Building Data Genome Project 2：Miller, C. 等，*Scientific Data* 7, 368（2020），<https://doi.org/10.1038/s41597-020-00712-x>，[Zenodo 3887306](https://zenodo.org/records/3887306)。Zenodo 页面写的是 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)，它的 GitHub 仓库里的许可文件写的是 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/)。两处不一致，所以按更严的办：原始数据不放进本仓；`results/` 和网页里由数据算出来的部分按 CC BY-SA 4.0 放出。改动：选了一个站点，去掉坏读数，按天汇总。

电价和气价来自美国能源信息署 2017 年全美商业平均价，见 [设计稿第 8 节](docs/design.md)。

这是 Wenjie Luo 的个人学习项目，写代码和文字时用了 AI 编程工具。

## In English

A monitoring project for a real university campus ({{n_buildings}} buildings, hourly electricity, chilled water and steam, 2016–2017, Building Data Genome Project 2). It checks meter data, defines energy metrics in DuckDB SQL, raises daily alarms, ranks which buildings to visit first, and traces two real events hour by hour.

With false alarms fixed at {{budget}} per building per week, gradient boosting found {{tree_recall}} of {{n_cases}} synthetic faults injected into a held-out four-month period, against {{rule1_recall}} for a same-weekday median rule. On electricity alone the two were level ({{tree_elec}} and {{rule1_elec}}), so the suggested first release covers electricity only and uses the simple rule. Visiting the top five buildings by estimated excess covers {{fs_waste}} of injected electricity waste, against {{fs_usage}} when visiting the biggest users.

There are no real fault labels: detection rates refer to injected faults, not real ones.
