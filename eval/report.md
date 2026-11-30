# PharmaFlow 评测报告

## 实验运行

| 配置 | 标签 | Run ID | 开始时间 | 用例 SHA-256 |
| --- | --- | --- | --- | --- |
| single-baseline | task12-round1 | 43eca884-a3af-4b0d-a40c-aab100ce5a3e | 2026-11-29T07:59:09.649819+00:00 | 3a2c122f779c020df416c9fe4837fcea71a4c5769c55382330d9c4830daff423 |
| multi-default | task12-round1 | 07b4e222-b268-4581-b852-68db95a551bc | 2026-11-29T08:06:54.55262+00:00 | 3a2c122f779c020df416c9fe4837fcea71a4c5769c55382330d9c4830daff423 |
| multi-no-compression | task12-round1 | dd32584e-124c-4037-9ac4-0d328b0dae4e | 2026-11-29T08:17:17.891251+00:00 | 3a2c122f779c020df416c9fe4837fcea71a4c5769c55382330d9c4830daff423 |
| multi-skills-inline | task12-round1 | 23444de1-d97c-4609-817c-1040b6491299 | 2026-11-29T08:27:53.11367+00:00 | 3a2c122f779c020df416c9fe4837fcea71a4c5769c55382330d9c4830daff423 |
| multi-default | task12-round2 | 237ae046-3264-460f-a2ed-4e45c0eb0fa1 | 2026-11-29T10:29:11.89392+00:00 | 7727f48f367b5d77a68de814b2a09219f84116ada39adc04695b7bdb11c7e44e |
| multi-default | task12-round3 | f9cb5558-4ec6-4d2e-b53b-c03eb64f7485 | 2026-11-30T01:27:19.993812+00:00 | 7727f48f367b5d77a68de814b2a09219f84116ada39adc04695b7bdb11c7e44e |
| multi-default | task12-round4 | 05374d08-a85e-4469-ac2a-870feb18063c | 2026-11-30T01:45:46.303316+00:00 | 7727f48f367b5d77a68de814b2a09219f84116ada39adc04695b7bdb11c7e44e |

## 配置汇总

配置汇总、类别和失败分布均采用所选运行中每个配置最新一轮。任务成功率和自愈恢复率排除回放未命中，自愈恢复率仅纳入执行了预置失败脚本的用例。参数、技能、Judge 和 token 的缺失值跳过。

| 配置 | 运行数 | 可评分数 | 工具选择准确率 | 参数合法率 | 技能选择准确率 | 3 轮内自愈恢复率 | 任务成功率 | 平均 Judge 分数 | 平均输入 token | 平均耗时 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| multi-default | 1 | 30 | 96.7% | 96.6% | 92.9% | 100.0% | 90.0% | 3.00 | 18252.6 | 18236.8 |
| multi-no-compression | 1 | 30 | 93.3% | 89.7% | 92.9% | 66.7% | 66.7% | 2.90 | 25840.1 | 19155.8 |
| multi-skills-inline | 1 | 30 | 86.7% | 82.8% | NULL | 100.0% | 56.7% | 2.11 | 26212.2 | 20791.9 |
| single-baseline | 1 | 30 | 63.3% | 88.5% | 92.9% | 100.0% | 60.0% | 2.89 | 19269.1 | 13399.8 |

## 按类别分布

| 配置 | 类别 | 可评分数 | 工具选择准确率 | 参数合法率 | 技能选择准确率 | 3 轮内自愈恢复率 | 任务成功率 | 平均 Judge 分数 | 平均输入 token | 平均耗时 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| multi-default | single_tool | 8 | 100.0% | 100.0% | 100.0% | NULL | 87.5% | 3.00 | 10016.9 | 11248.8 |
| multi-default | multi_hop | 8 | 87.5% | 87.5% | 100.0% | NULL | 87.5% | 3.00 | 32299.9 | 24451.2 |
| multi-default | self_healing | 6 | 100.0% | 100.0% | 0.0% | 100.0% | 100.0% | 3.00 | 7415.5 | 8761.5 |
| multi-default | conflict_check | 5 | 100.0% | 100.0% | 100.0% | NULL | 80.0% | 3.00 | 27491.2 | 26131.4 |
| multi-default | hitl | 3 | 100.0% | 100.0% | 100.0% | NULL | 100.0% | 3.00 | 9032.0 | 26093.0 |
| multi-no-compression | single_tool | 8 | 100.0% | 100.0% | 100.0% | NULL | 87.5% | 2.50 | 10661.2 | 11390.0 |
| multi-no-compression | multi_hop | 8 | 75.0% | 87.5% | 100.0% | NULL | 62.5% | 3.00 | 37101.2 | 24592.9 |
| multi-no-compression | self_healing | 6 | 100.0% | 100.0% | 0.0% | 66.7% | 83.3% | 3.00 | 7721.7 | 9620.3 |
| multi-no-compression | conflict_check | 5 | 100.0% | 60.0% | 100.0% | NULL | 0.0% | NULL | 64364.6 | 35419.8 |
| multi-no-compression | hitl | 3 | 100.0% | 100.0% | 100.0% | NULL | 100.0% | 3.00 | 8316.3 | 17329.7 |
| multi-skills-inline | single_tool | 8 | 100.0% | 100.0% | NULL | NULL | 87.5% | 2.50 | 10863.2 | 12728.9 |
| multi-skills-inline | multi_hop | 8 | 62.5% | 75.0% | NULL | NULL | 37.5% | 2.00 | 22030.2 | 18790.0 |
| multi-skills-inline | self_healing | 6 | 83.3% | 80.0% | NULL | 100.0% | 83.3% | NULL | 8265.0 | 8513.7 |
| multi-skills-inline | conflict_check | 5 | 100.0% | 60.0% | NULL | NULL | 0.0% | NULL | 90650.4 | 53294.4 |
| multi-skills-inline | hitl | 3 | 100.0% | 100.0% | NULL | NULL | 66.7% | 2.00 | 6792.3 | 18017.0 |
| single-baseline | single_tool | 8 | 62.5% | 75.0% | 100.0% | NULL | 50.0% | 2.00 | 11668.0 | 6597.0 |
| single-baseline | multi_hop | 8 | 50.0% | 87.5% | 100.0% | NULL | 50.0% | 3.00 | 34802.9 | 18011.5 |
| single-baseline | self_healing | 6 | 100.0% | 100.0% | 0.0% | 100.0% | 100.0% | 3.00 | 6895.0 | 5008.3 |
| single-baseline | conflict_check | 5 | 80.0% | 100.0% | 100.0% | NULL | 80.0% | 3.00 | 21358.4 | 19296.6 |
| single-baseline | hitl | 3 | 0.0% | NULL | 100.0% | NULL | 0.0% | NULL | 19381.7 | 26198.0 |

## 失败类型分布

| 配置 | 运行标签 | 失败类型 | 用例数 |
| --- | --- | --- | --- |
| multi-default | task12-round4 | extraction_error | 1 |
| multi-default | task12-round4 | invalid_args | 1 |
| multi-default | task12-round4 | rule_failed | 1 |
| multi-no-compression | task12-round1 | extraction_error | 3 |
| multi-no-compression | task12-round1 | invalid_args | 3 |
| multi-no-compression | task12-round1 | judge_below_threshold | 1 |
| multi-no-compression | task12-round1 | rule_failed | 1 |
| multi-no-compression | task12-round1 | tool_error | 1 |
| multi-no-compression | task12-round1 | wrong_tool | 1 |
| multi-skills-inline | task12-round1 | extraction_error | 3 |
| multi-skills-inline | task12-round1 | invalid_args | 5 |
| multi-skills-inline | task12-round1 | judge_below_threshold | 4 |
| multi-skills-inline | task12-round1 | wrong_tool | 1 |
| single-baseline | task12-round1 | invalid_args | 3 |
| single-baseline | task12-round1 | judge_below_threshold | 1 |
| single-baseline | task12-round1 | tool_error | 1 |
| single-baseline | task12-round1 | wrong_tool | 7 |

## 同一配置相邻运行差值

差值按所选运行的同配置时间序列计算，取当前轮减上一轮，pp 表示百分点。

| 配置 | 上次 Run ID | 当前 Run ID | 可评分数 | 工具选择 (pp) | 参数合法 (pp) | 技能选择 (pp) | 自愈恢复 (pp) | 任务成功 (pp) | Judge | 输入 token | 耗时 (ms) |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| multi-default | 07b4e222-b268-4581-b852-68db95a551bc | 237ae046-3264-460f-a2ed-4e45c0eb0fa1 | +0 | +0.0 | +0.0 | -7.1 | +33.3 | +6.7 | -0.18 | +1636.37 | +1350.93 |
| multi-default | 237ae046-3264-460f-a2ed-4e45c0eb0fa1 | f9cb5558-4ec6-4d2e-b53b-c03eb64f7485 | +0 | -3.3 | +3.4 | +0.0 | +0.0 | +3.3 | +0.36 | +2813.23 | +33.63 |
| multi-default | f9cb5558-4ec6-4d2e-b53b-c03eb64f7485 | 05374d08-a85e-4469-ac2a-870feb18063c | +0 | +6.7 | +3.4 | +7.1 | +0.0 | +16.7 | +0.00 | -2883.33 | -1369.63 |

## 回归用例

| 配置 | 上次 Run ID | 当前 Run ID | 用例 | 失败类型 | 上次 trace | 当前 trace |
| --- | --- | --- | --- | --- | --- | --- |
| multi-default | 07b4e222-b268-4581-b852-68db95a551bc | 237ae046-3264-460f-a2ed-4e45c0eb0fa1 | A01 | judge_below_threshold | [216c86676eb67e2e0d9e5a3f04596fc9](https://us.cloud.langfuse.com/trace/216c86676eb67e2e0d9e5a3f04596fc9) | [762b7a24b9277967c9d76b80584b9b39](https://us.cloud.langfuse.com/trace/762b7a24b9277967c9d76b80584b9b39) |
| multi-default | 07b4e222-b268-4581-b852-68db95a551bc | 237ae046-3264-460f-a2ed-4e45c0eb0fa1 | M03 | invalid_args | [9fb5f82315f28977344c674e8b3fc839](https://us.cloud.langfuse.com/trace/9fb5f82315f28977344c674e8b3fc839) | [84e405e6489dde34aa28e1c58d41c15c](https://us.cloud.langfuse.com/trace/84e405e6489dde34aa28e1c58d41c15c) |
| multi-default | 237ae046-3264-460f-a2ed-4e45c0eb0fa1 | f9cb5558-4ec6-4d2e-b53b-c03eb64f7485 | C01 | extraction_error | [bb72c49d84bca517db5eca479d7255bc](https://us.cloud.langfuse.com/trace/bb72c49d84bca517db5eca479d7255bc) | [c1f139a3106869d259bc7b37fc44b57e](https://us.cloud.langfuse.com/trace/c1f139a3106869d259bc7b37fc44b57e) |
| multi-default | 237ae046-3264-460f-a2ed-4e45c0eb0fa1 | f9cb5558-4ec6-4d2e-b53b-c03eb64f7485 | S07 | step_limit | [0d5879947f70a06a570f6dae8e750694](https://us.cloud.langfuse.com/trace/0d5879947f70a06a570f6dae8e750694) | [9577d05e1ea24c1f4fb6acaf43047f54](https://us.cloud.langfuse.com/trace/9577d05e1ea24c1f4fb6acaf43047f54) |
| multi-default | f9cb5558-4ec6-4d2e-b53b-c03eb64f7485 | 05374d08-a85e-4469-ac2a-870feb18063c | S01 | rule_failed | [f472e6fd57f0296aecec34ab98325d27](https://us.cloud.langfuse.com/trace/f472e6fd57f0296aecec34ab98325d27) | [2259d520e9dfa02b044d2ed9d10d0184](https://us.cloud.langfuse.com/trace/2259d520e9dfa02b044d2ed9d10d0184) |

## 检索评测

检索 Run ID 为 2e7a2d17-2a23-4734-9f2e-bc76a8dcc701。

| 方法 | 查询数 | Recall@8 | MRR |
| --- | --- | --- | --- |
| dense | 15 | 0.6333 | 0.5217 |
| hybrid | 15 | 0.8667 | 0.7083 |
| hybrid_rerank | 15 | 0.8667 | 0.7778 |

## Judge 与人工复核

一致率按 Judge 和人工的通过结论计算。

| 配置 | 复核数 | 一致数 | 一致率 |
| --- | --- | --- | --- |
| 全部 | 6 | 5 | 83.3% |
| multi-default | 6 | 5 | 83.3% |

| 配置 | Run ID | 用例 | 误判 | Judge 分数 | 人工覆盖 | 人工有据 | 人工口径 | 备注 | trace |
| --- | --- | --- | --- | --- | --- | --- | --- | --- | --- |
| multi-default | 07b4e222-b268-4581-b852-68db95a551bc | M03 | 误通过 | 3 | 通过 | 未通过 | 通过 | warnings_and_cautions 返回 truncated=true 并在 5.3 末尾截断而未包含 5.4 正文，回答未说明截断，反而断言警示段落未给出发生率且发生率在未查询的 6.1 章节。 | [9fb5f82315f28977344c674e8b3fc839](https://us.cloud.langfuse.com/trace/9fb5f82315f28977344c674e8b3fc839) |
