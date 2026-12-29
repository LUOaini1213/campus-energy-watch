# 数据许可

`results/` 里的文件，以及 `docs/index.html` 和 `docs/img/` 里由数据画出来的内容，来自：

Miller, C., Kathirgamanathan, A., Picchetti, B. 等。The Building Data Genome Project 2, energy meter data from the ASHRAE Great Energy Predictor III competition. *Scientific Data* 7, 368（2020）。<https://doi.org/10.1038/s41597-020-00712-x>

- 下载自 <https://github.com/buds-lab/building-data-genome-project-2>，提交 `9b97ccbe90096aff42ed4fd6493bf7ae692d7118`。
- Zenodo 页面 <https://zenodo.org/records/3887306> 写的许可是 CC BY 4.0；上面仓库里的 LICENSE 文件写的是 CC BY-SA 4.0。
- 两处不一致，这里按更严的办：上述派生内容按 [CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/) 放出。
- 改动：只取 Bull 站点里合格的楼，去掉坏读数，按天和按月汇总，算出指标、预期值和报警；假故障的结果是在真实读数上加了合成的用量。

原始数据不在本仓里。代码按 [LICENSE](LICENSE)（MIT）。
