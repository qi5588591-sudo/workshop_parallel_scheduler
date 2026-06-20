# 多工序协同作业下的车间整修任务调度与资源分配优化

本项目用于求解数学建模校赛 B 题：在 A、B、C、D、E 五个车间的整修任务中，考虑工序顺序、设备数量、跨车间转运时间、双班组协同和设备购置预算等约束，建立可执行调度模型，并给出四个问题的调度方案。

## 1. 核心假设

本项目采用修正后的题意假设：

1. 同一道工序中，允许不同类型设备共同完成该工序；
2. 当同类型设备有多台时，允许它们同时作业并分担同一道工序的工程量；
3. 同一设备同一时刻只能服务一道工序；
4. 同一车间内部工序必须按照题目给定顺序执行；
5. 同一车间内部转运时间忽略；
6. 不同车间之间转运时间按照距离和 2 m/s 的移动速度计算；
7. 问题 4 中新增设备购置总费用不超过 500000 元。

若某工序中设备类型 r 投入 n 台同类设备，则该类型设备完成对应工作量的时间为：

```text
t = ceil(Q / (v * n) * 3600)
```

若同一工序需要多类设备共同完成，则该工序完工时间取各类设备作业完成时间的最大值。

## 2. 项目结构

```text
workshop_parallel_scheduler/
├─ data/
│  └─ B-附件.xlsx
├─ docs/
│  └─ paper_outline.md
├─ outputs/
│  ├─ q1_work_records.csv
│  ├─ q1_move_records.csv
│  ├─ q1_device_timeline.csv
│  ├─ q2_work_records.csv
│  ├─ q2_move_records.csv
│  ├─ q2_device_timeline.csv
│  ├─ q2_strategy_compare.csv
│  ├─ q3_work_records.csv
│  ├─ q3_move_records.csv
│  ├─ q3_device_timeline.csv
│  ├─ q3_strategy_compare.csv
│  ├─ q4_work_records.csv
│  ├─ q4_move_records.csv
│  ├─ q4_device_timeline.csv
│  ├─ q4_strategy_compare.csv
│  ├─ q4_purchase_compare.csv
│  └─ archive/
│     └─ 历史权重搜索结果
├─ scripts/
│  └─ 后续可视化脚本目录
├─ src/
│  ├─ data.py
│  ├─ utils.py
│  ├─ beam_search_scheduler.py
│  ├─ solve_q1.py
│  ├─ solve_q2.py
│  ├─ solve_q3.py
│  ├─ solve_q4.py
│  ├─ check_feasibility.py
│  └─ search_hybrid_weights.py
└─ README.md
```

其中：

- `src/data.py`：题目数据、设备数量、工序数据、距离数据和购置价格；
- `src/utils.py`：时间换算、设备生成、转运记录、作业记录和 CSV 保存工具；
- `src/beam_search_scheduler.py`：Beam Search、分支限界束搜索实验函数、序列邻域搜索算法；
- `src/solve_q1.py` 至 `src/solve_q4.py`：四个问题的正式求解脚本；
- `src/check_feasibility.py`：结果可行性检查脚本；
- `src/search_hybrid_weights.py`：历史参数搜索脚本，保留用于追溯，不作为最终主流程。

## 3. 运行环境

核心求解只依赖 Python 标准库。

```text
Python 3.8+
```

后续若生成图表，建议安装：

```bash
pip install pandas matplotlib openpyxl
```

## 4. 运行方法

在项目根目录运行：

```bash
python src/solve_q1.py
python src/solve_q2.py
python src/solve_q3.py
python src/solve_q4.py
python src/check_feasibility.py
```

其中 `check_feasibility.py` 会检查：

- 同一设备作业是否重叠；
- 同一设备完整时间线是否重叠；
- 车间内部工序顺序是否违反；
- 作业持续时间记录是否一致；
- 转运时间记录是否一致；
- 问题 4 是否超过预算。

## 5. 求解方法概述

### 问题 1

问题 1 只考虑班组 1 完成 A 车间任务。由于 A 车间工序顺序固定，采用顺序推进计算：

```text
A1 -> A2 -> A3
```

每道工序内部按多类设备共同作业、同类设备并行分担的规则计算持续时间。

### 问题 2 和问题 3

问题 2 为单班组多车间调度，问题 3 为双班组协同调度。二者采用统一的“车间序列编码 + 邻域搜索”框架：

1. 将完整调度表示为车间序列；
2. 同一车间第 k 次出现表示该车间第 k 道工序，因此天然满足车间内部工序顺序；
3. 使用 Beam Search 得到较优初始序列；
4. 对序列进行交换、插入、区间反转等邻域扰动；
5. 采用模拟退火式接受准则跳出局部最优；
6. 对每个候选序列重新解码为完整设备调度方案；
7. 以总完工时间 Cmax 最小为目标。

该方法在代码中对应策略名：

```text
sequence_local_search
```

### 问题 4

问题 4 在问题 3 基础上加入设备购置决策。求解流程为：

1. 枚举预算内可行购置方案；
2. 用快速启发式筛选候选购置方案；
3. 保留历史搜索得到的强候选方案；
4. 对候选方案分别比较 `all_team1`、`all_team2`、`balanced` 三种部署方式；
5. 对最有希望的购置方案使用 `sequence_local_search` 精修调度；
6. 在预算约束内选择总完工时间最短的购置与调度组合。

## 6. 当前最优结果

| 问题 | 最优策略 | 最短完成时间(s) | 最短完成时间 |
|---|---|---:|---:|
| 问题 1 | 固定顺序并行计算 | 37280 | 10:21:20 |
| 问题 2 | sequence_local_search | 144880 | 40:14:40 |
| 问题 3 | sequence_local_search | 73545 | 20:25:45 |
| 问题 4 | sequence_local_search | 32325 | 08:58:45 |

问题 4 当前最优购置方案为：

```text
精密灌装机 × 1
自动传感多功能机 × 3
高速抛光机 × 3
总费用：500000 元
```

三种部署方式 `all_team1`、`all_team2`、`balanced` 在当前最优方案下得到的最短工期相同，输出中默认排序显示 `all_team1`。

## 7. 输出文件说明

每个问题的主要输出包括：

- `q*_work_records.csv`：设备作业记录；
- `q*_move_records.csv`：设备跨车间转运记录；
- `q*_device_timeline.csv`：设备等待、移动、作业完整时间线；
- `q*_strategy_compare.csv`：多策略结果对比，问题 2 至问题 4 使用；
- `q4_purchase_compare.csv`：问题 4 购置方案对比。

`work_records.csv` 末尾包含该问题的总完成时间汇总。

## 8. 后续论文与可视化建议

建议论文中优先呈现以下图表：

1. 问题 2、3、4 的策略对比柱状图；
2. 问题 4 购置方案费用-工期散点图；
3. 问题 3 或问题 4 的设备甘特图；
4. `sequence_local_search` 的迭代改进曲线。

论文写作提纲见：

```text
docs/paper_outline.md
```

论文格式规范备忘见：

```text
docs/paper_format_requirements.md
```
