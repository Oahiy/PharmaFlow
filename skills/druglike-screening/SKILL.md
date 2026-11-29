---
name: druglike-screening
description: 对候选分子计算 RDKit 性质并按 Lipinski 和 PAINS 筛选。适用于解释性质和筛选结果、按靶点调整阈值，或对派生性质数据自定义排序、统计和画图。
---

# 候选分子类药性筛选

从用户原始请求取得 SMILES 列表或数据集 ID。项目内置候选集的 ID 为 `candidates`。按输入顺序报告逐条结果，保留用户提供的标识。无法解析的 SMILES 与有效分子分别按计算结果呈现。用户要求每条输入只列一行时，每个标识、结果或解析错误写在同一行，最后一行结束答复。

## 选择确定性工具

- 用 `compute_properties` 计算分子量 MW、辛醇/水分配系数的对数 LogP、氢键供体数 HBD、氢键受体数 HBA、拓扑极性表面积 TPSA 和 QED。QED 是取值 0–1 的综合类药性评分，汇总多项分子性质的适宜程度，用于候选排序和描述。 [RDKit QED 文档](https://www.rdkit.org/docs/source/rdkit.Chem.QED.html)
- 用 `filter_druglike` 执行 Lipinski 与 PAINS 筛选。Lipinski 默认 MW ≤ 500 Da、LogP ≤ 5、HBD ≤ 5、HBA ≤ 10，`max_violations` 默认为 0。省略 `thresholds` 即使用默认条件，同一份数据和条件只调用一次。PAINS 是 RDKit FilterCatalog 匹配到的潜在测定干扰结构警示，命中项由 `pains_alerts` 给出。`passes_filter` 为真需要同时满足 Lipinski 条件及零 PAINS 命中。报告总数与通过数时，使用返回的总行数及 `passes_filter` 为真的行数。 [RDKit 筛选说明](https://www.rdkit.org/docs/GettingStartedInPython.html)

## 按靶点调整阈值

按靶点与用户的筛选目标解释阈值。KRAS G12C 已上市药物 sotorasib 的 MW 约为 560.6 Da，adagrasib 约为 604.1 Da，均超出传统的 500 Da 上限。需要纳入这类参照分子时，可用 `filter_druglike` 的 `thresholds` 修改 `max_mw`，并列出采用的阈值、调整依据及筛选结果。若用户明确要求默认 Lipinski 和 PAINS 条件，按默认值执行。 [LUMAKRAS 说明书](https://www.accessdata.fda.gov/drugsatfda_docs/label/2024/214665s012lbl.pdf) [KRAZATI 说明书](https://www.accessdata.fda.gov/drugsatfda_docs/label/2026/216340s011lbl.pdf)

## 自定义排序、统计和图表

1. 需要用分子性质做自定义排序、统计或画图时，先用 `export_properties` 根据源数据集生成派生 CSV。报告 `invalid_rows` 中被排除的行及原因。若未生成派生 `dataset_id`，说明没有可供分析的有效记录并结束该项分析。历史中已有本次需要的派生数据集 ID 时，可直接复用。
2. 把派生 `dataset_id` 加入 `run_python` 的 `dataset_ids`。脚本只从 `/work/input` 读取已提供的 CSV，使用工具计算的性质和源数据中的结构，禁止手写 SMILES。使用导出结果列出的列名，图表保存为 `/work/output/*.png`。每次模型回复至多发起一次 `run_python` 调用。
3. 执行出错时，按返回的原始错误处理。代码错误根据 traceback 修改脚本并核对列名和数据。超时或内存超限时缩小计算或数据规模。输入文件缺失时先确认派生数据集 ID 和输入路径。最终报告实际得到的结果及仍未完成的部分。
