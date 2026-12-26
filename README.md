# 共享单车次日早晚租用量预测

每天 20:00，用已经收到的历史记录预测次日两个时段的系统租用量。这个项目用华盛顿特区 Capital Bikeshare 2011 至 2012 年的数据，比较上周同期、岭回归和随机森林。模型输入只含目标日的星期、月份，以及 1、7、14、21 和 28 天前相同时段的总量。

[阅读 10 页报告](output/pdf/共享单车次日预测_期末大作业.pdf) · [逐日结果](results/paired.csv) · [汇总指标](results/metrics.csv) · [数据来源](https://archive.ics.uci.edu/dataset/275/bike+sharing+dataset)

## 一条命令核验已有结果

在包含本文件的目录运行。只需 Python 3.9 或更新版本的标准库，离线可用。脚本只读取文件，不拟合模型，也不会生成新的预测。

```sh
python3 verify.py
```

脚本先按 [SHA256SUMS](SHA256SUMS) 检查随附包各文件的字节内容，再读入已保存的结果，核对 78 行滚动验证成绩、184 条发报记录、920 组历史日期与计数和 40 行汇总指标。末行以 `Verified frozen hashes` 开头表示成功。若只要复核某次运行，用 `python3 verify.py results` 指定结果目录。文件变更时，先根据报错检查对应文件与换行格式。

## 如何读结果

按 2012 年第一至第三季度逐季扩展训练窗口，用所有验证日的平均绝对误差（MAE）选择模型。早晚均选中正则强度为 10 的岭回归。下表比较最后一个季度中目标完整且三种方法均可预测的日期，每个时段单独配对，单位为租用次数。MAE 越小越好。

| 当地时段 | 可比日期 | 上周同期 | 岭回归 | 随机森林 | 岭回归较上周同期少错 |
|---|---:|---:|---:|---:|---:|
| 07:00 至 10:00 前 | 81 天 | 279.88 | 215.21 | 216.52 | 23.10% |
| 16:00 至 19:00 前 | 86 天 | 386.36 | 252.01 | 286.02 | 34.77% |

早间绝对误差中位数由 132.00 变为 132.72 次。平均误差下降主要体现在较大的偏差上。缺历史时，模型策略依次回退到上周同期和训练期同星期同时段的中位数。纳入所有有完整观测的日期后，早间 90 天、晚间 91 天，模型策略的 MAE 分别比对应对照低 19.73% 和 32.44%。以上比较见报告第 7 至 9 页。

每条记录按小时起点标记，缺一个小时就将整个三小时窗口视为缺失，零计数照常保留。回测假定各小时结束 30 分钟后数据可用。原始文件无法验证这一延迟。研究只考察一个城市的一个留出季度，结果不能直接用于估计单个站点缺车数或调度收益。

## 在新目录从头复现

以下命令面向 macOS 或 Linux。原计算使用 Apple Silicon、macOS 27.0.1、Python 3.12.16、NumPy 2.2.6、SciPy 1.18.1、scikit-learn 1.7.2、Matplotlib 3.10.7。依赖版本见 [requirements.txt](requirements.txt)。绘图需要中文字体，如 Hiragino Sans GB、微软雅黑或 Noto Sans CJK SC。

```sh
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m pip check
python -m unittest -v
```

9 项单元测试只用合成数据。接下来会下载原始数据并重新拟合。请使用新的输出目录，保留随附的 `results/`。只想阅读或核验报告时可跳过本节。

```sh
python run.py tune --out reproduction
python run.py holdout --out reproduction
python verify.py reproduction
python check_ridge.py reproduction
python plot.py reproduction
```

1. [数据程序](bike_data.py) 从 [UCI 下载 ZIP](https://archive.ics.uci.edu/static/public/275/bike+sharing+dataset.zip) 到内存并检查 SHA-256。也可下载后在两条 `run.py` 命令及 `check_ridge.py` 命令末尾分别加上 `--archive /path/to/bike.zip`。原包校验值见 [frozen.json](results/frozen.json) 的 `sha256`。本项目只包含派生结果。
2. [训练与预测](run.py) 先在每折训练集上拟合预处理步骤，分别测试 6 个岭回归参数和 6 组随机森林参数。开发阶段只取 2012 年 10 月 1 日以前的数据，固定选择并保存配置、源码与验证文件校验值。随机森林使用 300 棵树和随机种子 42。
3. 留出命令核对这些文件后，用整个开发期重新拟合每种方法选中的配置。每日先保存早晚预测，再读入当日观测供后续日使用，模型参数保持固定。程序拒绝覆盖已发报的目录。同一季度的复现不提供新的独立测试样本。
4. [评分](metrics.py) 按日期和时段连接真值。[复核](verify.py) 按日重算 MAE、RMSE 和分组差值。若矩阵计算出现数值告警，检查 [岭回归独立验算](check_ridge.py) 与 [原始核对结果](results/ridge_check.txt)。该脚本用开发期数据和发报时已知的输入，通过线性方程复核岭回归预测，最大绝对差须低于 0.0000001 次。运行时间、散列和浮点尾数可能因环境而异。

## 重建报告

已附可直接阅读的 PDF。若需要重新排版，使用 macOS 上的 Python 3.12 和系统字体华文黑体、宋体、Menlo、Arial。激活虚拟环境后运行以下命令。生成报告无需原始 ZIP、建模环境或网络连接，依赖安装完毕即可离线运行。

```sh
python -m pip install -r requirements-report.txt
python build_report.py
```

[生成脚本](build_report.py) 校验随附的冻结文件，直接读取源代码、表格与逐日结果。输出位于 `output/regenerated/`，不改动随附报告。若需署名，可一并提供 `--name` 与 `--student-id`。如果有实际可访问的项目仓库，可用 `--github` 提供网址。参数详见 `python build_report.py --help`。

## 文件与字段

| 文件 | 说明 |
|---|---|
| [按小时汇总](results/dev_hourly.csv) · [缺失时点](results/dev_gaps.csv) | 开发期探索数据，分工作日与非工作日 |
| [各折成绩](results/folds.csv) · [逐日验证](results/validation.csv) | 三个验证季度的汇总和逐日预测 |
| [发报明细](results/issued.csv) · [对齐真值](results/paired.csv) | 前晚可用信息、预测及历史来源日期。后者增加当日观测、工作日标记及可比日标记 |
| [覆盖记录](results/holdout.json) · [评价表](results/metrics.csv) | 训练样本、回退次数、评分天数和各方法误差 |
| [绘图程序](plot.py) · [小时分布](results/hourly.png) · [验证表现](results/tuning.png) · [留出表现](results/holdout.png) | 只读取已保存的结果表 |
| [单元测试](test_bike.py) | 时间隔离、缺失与零、延迟、数据格式、回退顺序和评分测试 |

AM 和 PM 分别代表早晚窗口。空值表示观测不全或无法用该方法预测。`week` 为上周同期，`policy` 为包含模型的回退策略，`naive` 为仅使用上周同期与训练期中位数的对照策略。`common` 按相同时段的共同日期计算，`all_observed` 使用全部目标完整日。`delta_mae` 为当前方法的 MAE 减去对应对照的 MAE。

## 数据与引用

- Fanaee-T, H. (2013). [Bike Sharing](https://doi.org/10.24432/C5W894). UCI Machine Learning Repository. 数据采用 [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/)。本项目将原始小时记录汇总到两个三小时窗口，派生历史特征、预测和评价指标。
- Fanaee-T, H. & Gama, J. (2014). [Event labeling combining ensemble detectors and background knowledge](https://doi.org/10.1007/s13748-013-0040-3). *Progress in Artificial Intelligence*, 2, 113–127.
