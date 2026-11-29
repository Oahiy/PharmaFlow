# CTCAE 分级与 ClinicalTrials.gov 登记表

## CTCAE 事件强度

CTCAE 为每个事件术语定义适用的强度级别。按研究实际采用的版本、术语和数据表脚注读取级别。各级的一般含义如下。 [NCI CTCAE 与不良事件报告](https://dctd.cancer.gov/research/ctep-trials/for-sites/adverse-events)

| 级别 | 一般含义 |
| --- | --- |
| 1 | 轻度，可能仅有临床或诊断观察 |
| 2 | 中度，可能需要局部或轻微干预，或限制工具性日常活动 |
| 3 | 重度或具有显著医学意义，可能需住院或限制自理活动 |
| 4 | 危及生命，需要紧急干预 |
| 5 | 与该不良事件相关的死亡 |

`any_grade` 指来源所报告的任意级别。`grade_3_or_higher` 所含范围为 3 级及以上，包括适用且已报告的 5 级。`grade_3_to_4` 限于 3–4 级。报告范围以标题和脚注为准，折叠或缺失的级别保留原样。归因是单独的维度。只有原文明确归因为治疗相关时，才使用 `treatment_related`。

## ClinicalTrials.gov 全因计数

`adverseEventsModule` 分别记录严重事件和其他事件，工具把 `seriousEvents` 与 `otherEvents` 映射为 `serious` 和 `other`。两类表均按全因统计。严重事件按结局或监管报告标准判定，例如死亡、危及生命、住院或延长住院、持久或显著失能、先天异常，以及需要干预的重要医学事件。CTCAE 级别衡量单一事件的强度，严重事件分类依据其后果和报告标准。两者必须分别引用，登记表缺少分级时，到报告了该指标的论文或说明书核实 ≥3 级数据。 [FDA 严重不良事件定义](https://www.fda.gov/safety/reporting-serious-problems-fda/what-serious-adverse-event)

`frequencyThreshold` 是登记表列示其他事件时采用的频率门槛。结合 `timeFrame`、表格说明和各组定义解释覆盖范围。`matched_count` 与 `returned_count` 描述工具筛选和返回的条目数，频率门槛决定源表中有哪些其他事件条目。只有源表明确给出零例时才报告为零。分组发生率使用受影响人数 `num_affected` 和相应风险人数 `num_at_risk`，`num_events` 是事件次数。同一患者可能有多种事件，也可能出现在两个类别，按汇总人数或各行的实际分母解读。

## 说明书与登记表联读

把 openFDA 的 `adverse_reactions_table` 表题、脚注和安全性人群与 NCT 登记信息逐项对应。部分说明书列的是 CTCAE 任意级别与 3–4 级，部分使用实验室异常、药品不良反应或其他摘要口径。核对术语定义、归因、组别、剂量、分期、样本量、随访时间和数据截点。核实说明书表是否合并多个队列，以及基线或分析分母是否随项目变化。举例时以本轮查到的表为准，表题中明确标注 CodeBreaK 100 的记录归入 CodeBreaK 100。 [LUMAKRAS 说明书](https://www.accessdata.fda.gov/drugsatfda_docs/label/2024/214665s012lbl.pdf)

发现表格归因、分级、试验或分母有差异时，分别给出两条出处和各自适用的口径。对齐这些维度后，使用程序返回的区间核查结果定位需要进一步核对的方法段、补充表或更新报告。
