# PharmaFlow Agent

开源、**本地自托管（Local-first）**的药物早期研发证据核查与分子评估多智能体工作台。数据与私有候选分子全程保留在本机，自带任意 OpenAI 兼容 API Key 即可一键运行；同时内置 **KRAS G12C**（`sotorasib`、`adagrasib` 与 ChEMBL 候选化合物集）离线示例与可复现评测集，并支持任意药物/靶点的在线检索与自定义本地语料入库：

| 核心场景 | 工作流闭环 |
| --- | --- |
| **临床安全性证据核查** | 联合检索 PubMed 摘要、ClinicalTrials.gov 试验结果与 openFDA 药品说明书（自动解析说明书商品名与分级列头）；按药物、试验分期、剂量、人群、分级与归因对齐口径，基于 Wilson 置信区间识别跨源冲突并自动补充检索缺口。 |
| **候选分子类药性筛选** | 支持拖拽 CSV、直接粘贴 SMILES 或下载模板快速导入分子库；由 `chem-mcp`（RDKit）确定性计算描述符并执行可配置 Lipinski 与 PAINS 过滤，开放式排序、统计与作图由一次性受限 Docker 沙盒执行并支持按错误类型自愈。 |
| **人工审批下的分子改造** | RDKit 按预定义反应 SMARTS 枚举降 LogP 类似物，模型负责排序与化学性质权衡说明；通过子图级 `interrupt()` 暂停等待人工勾选或编辑 SMILES，恢复后重算性质并将确认的筛选模板持久化至长期记忆。 |

**技术栈**：Python 3.12 · LangGraph · FastMCP（stdio / Streamable HTTP）· RDKit · Qdrant + FastEmbed · PostgreSQL（Checkpointer / Store / Eval SQL）· Docker SDK Sandbox · FastAPI + SSE · React 19 + TypeScript + Vite + Tailwind CSS + Nginx · Langfuse Cloud（可选）

文档导航：[评测手册](docs/eval.md) · [评测报告](eval/report.md) · [lit-mcp 说明](docs/lit-mcp.md) · [chem-mcp 说明](docs/chem-mcp.md) · [开源协议 (MIT)](LICENSE)

---

## 系统架构与状态流转

### 服务拓扑与数据边界

```mermaid
flowchart LR
    Browser["浏览器"] --> WEB
    subgraph Compose["Docker Compose 内网"]
        WEB["web · React + Nginx<br/>三栏科研工作台 / 2D 分子卡片 / 森林图 / 审批台"] -->|"同源反代 HTTP + SSE"| API["api · FastAPI + LangGraph<br/>编排 / 技能加载 / RDKit SVG / 沙盒调度"]
        API -->|"长期 Streamable HTTP 会话"| Lit["lit-mcp<br/>文献 / 试验 / 说明书 / 混合检索"]
        API -->|"长期 Streamable HTTP 会话"| Chem["chem-mcp<br/>RDKit 性质 / 筛选 / 类似物枚举"]
        API -->|"检查点、会话目录与长期记忆模板"| PG[("PostgreSQL 16")]
        Lit -->|"Dense + BM25 + RRF"| QD[("Qdrant")]
    end
    Lit --> Sources["PubMed · ClinicalTrials.gov · openFDA"]
    API -->|"Docker SDK (put/get_archive)"| Sandbox["一次性 Python 沙盒容器<br/>无网络 / 非 root / 512 MiB / 15s"]
    API --> Models["OpenAI 兼容推理端点<br/>DeepSeek / Qwen"]
    API -.-> Traces["Langfuse Cloud"]
```

- **双模 MCP 会话**：本地开发与离线评测通过 `stdio` 拉起子进程并显式注入回放环境变量；Compose 部署通过内网 `Streamable HTTP` 暴露 `lit-mcp` 与 `chem-mcp`（不映射宿主机端口），`api` 启动时通过 `client.session()` 建立长期有状态会话。
- **最小权限数据卷隔离**：用户上传的原始 CSV 写入 `uploads_data`（`api` 读写、`chem-mcp` `:ro` 只读）；`chem-mcp` 的 `export_properties` 将派生描述符 CSV（`upload_derived_*`）写入独立的 `derived_data`（`chem-mcp` 读写、`api` `:ro` 只读）；`api` 通过 Docker archive API 将指定 CSV 传入一次性沙盒容器，并将产出的 PNG 图表持久化至 `artifacts_data`。

### 多智能体编排与子图审批状态机

```mermaid
flowchart TD
    Start["用户请求"] --> Planner["Planner<br/>按靶点召回筛选模板 + 生成结构化子任务计划"]
    Planner -->|"Send 并行派发"| Lit["LitResearcher 子图<br/>lit-mcp 检索 + 摘要结构化抽取"]
    Planner -->|"Send 并行派发 (最多 1 个)"| React
    Planner -->|"无需工具子任务"| Reporter

    subgraph Mol["MolAnalyst 子图"]
        React["react"] -->|"工具调用"| Tools["tools (chem-mcp / run_python)"]
        Tools --> React
        React -->|"存在枚举类似物候选"| Approve["approve_analogs"]
        React -->|"无审批项"| Finalize["finalize"]
        Approve -->|"interrupt() 推送候选清单"| Paused["PostgreSQL 检查点挂起<br/>等待人工勾选 / 编辑 SMILES"]
        Paused -->|"Command(resume=...) 回传确认 SMILES 与模板"| Approve
        Approve -->|"RDKit 校验通过"| Recompute["recompute_approved<br/>重算性质与类药性过滤"]
        Recompute --> Finalize
    end

    Lit --> Join{"所有已派发分支完成"}
    Finalize --> Join
    Join -->|"开启 AE 核查"| Review["ReviewAEEvidence<br/>跨分支证据去重 + 口径与 Wilson 区间核查"]
    Join -->|"常规任务"| Critic["Critic<br/>子任务完整性 + 引用 ID 真实性核查"]
    Review -->|"存在缺口 / 未解释冲突 / 登记表截断"| Retry["Send 重派待补检分支 (最多 2 轮)"]
    Critic -->|"结果缺失 / 未核实引用"| Retry
    Retry --> Lit
    Retry --> React
    Review -->|"核查通过或达回环上限"| Reporter["Reporter<br/>输出带出处报告与对比表 + 写入已确认模板"]
    Critic -->|"核查通过或达回环上限"| Reporter
```

---

## 核心技术亮点

- **并行多智能体与上下文预算控制**：`Planner` 通过 `with_structured_output(method="function_calling")` 生成子任务并用 `Send` 并行派发独立分支；同时内置工具返回冗余字段裁剪、worker 结构化结论回传，以及超出 token 预算时按**完整工具调用轮次**切分的历史摘要压缩（保留全部原始引用 ID 与数据集 ID，避免产生悬空 `ToolMessage`）。
- **临床安全性口径对齐与冲突核查**：ClinicalTrials.gov 登记表与 openFDA 说明书 HTML 分级表由确定性代码解析，PubMed 摘要由轻量模型抽取并强制校验原文逐字引句与数值（无法核实即丢弃）。仅在同一试验且药物、剂量、人群、严重程度分级、归因全部对齐时计算 Wilson 95% 置信区间判定真冲突；口径不同仅列明差异维度，避免假冲突误报。
- **规则受限的分子改造与跨实例 HITL**：严禁模型手写 SMILES，统一由 RDKit 基于 5 条降 LogP 反应规则枚举并校验化学合法性。审批节点内聚在 `MolAnalyst` 子图中，基于 PostgreSQL 共享连接池持久化检查点，支持 API 容器重启或多实例负载均衡下的断点恢复，并将人工确认的“靶点 → Lipinski 阈值 + 检索词”存入 `AsyncPostgresStore` 跨会话精确召回。
- **隔离沙盒与分类自愈**：每次 `run_python` 均创建一次性 Docker 容器（`network_mode="none"`、非 root `10001:10001`、1 核 CPU、512 MiB 内存且禁用额外 swap、`pids_limit=64`、`cap_drop=["ALL"]`、`no-new-privileges`、临时/缓存目录 `tmpfs` 限额与单文件 16 MiB `fsize` 上限、默认并发上限 2、执行超时 15 秒）。代码异常回传精简 traceback 供模型最多 3 轮自动修复；超时与 `OOMKilled` 明确提示缩小计算规模而非原样盲目重试；非法 SMILES 在 `chem-mcp` 层逐条隔离。
- **本地混合检索与重排**：基于 Qdrant 单集合同时存储 FastEmbed `bge-small-en-v1.5` 稠密向量与开启 IDF 修正的 `Qdrant/bm25` 稀疏向量，查询经药物别名扩展后以 `prefetch + RRF` 融合召回 Top-30，再由 CPU 端 Cross-Encoder 重排输出带精确引用 ID 的 Top-8 证据片段。
- **开放标准 Agent Skills 按需加载**：将不良事件可比性核查（`ae-comparability`）与类药性筛选（`druglike-screening`）的操作规程及参考表编写为符合 [Agent Skills 规范](https://agentskills.io/specification) 的 `SKILL.md`。常驻系统提示词仅保留技能名与简介，按需调用 `load_skill` 与受路径边界保护的 `read_skill_file`，同一套技能可直接接入 Claude Code 或 Kiro。
- **可复现录制回放与 SQL 评测闭环**：外部文献/试验/说明书 HTTP 响应支持 `live` / `record` / `replay` 三模式切换。评测结果写入 PostgreSQL 的 `eval` schema，通过手写 SQL（含 `LAG` 窗口函数与按用例自连接）直接生成跨配置汇总、按类别/失败类型分布、相邻轮次差值及带 Langfuse Trace 链接的回归清单。

---

## 快速开始（3 步本地一键启动）

### 方式一：直接拉取预构建镜像（推荐，无需本地编译）

准备 Docker Engine（或 Docker Desktop / Colima，给虚拟机分配至少 **4 GiB** 内存）。已运行的 Colima 可先调整内存：

```sh
colima stop && colima start --memory 4
```

只需填入 1 个 `LLM_API_KEY` 即可启动全部服务（`LLM_CHEAP_MODEL` 留空时自动复用 `LLM_MODEL`；未配置 Langfuse 凭据时自动关闭追踪）：

```sh
# 1. 下载预构建 Compose 与环境模板
curl -fsSLO https://raw.githubusercontent.com/Oahiy/PharmaFlow/main/docker-compose.release.yml
curl -fsSL https://raw.githubusercontent.com/Oahiy/PharmaFlow/main/.env.example -o .env

# 2. 编辑 .env，至少填入 LLM_API_KEY（可按需切换模型与端点，见下方示例）

# 3. 一条命令拉取全部服务与沙盒镜像并后台启动
docker compose -f docker-compose.release.yml up -d
```

服务就绪后，打开浏览器访问 Web 科研工作台：`http://127.0.0.1:8080`（API 地址为 `http://127.0.0.1:8000`）。

### 方式二：从源码本地构建

```sh
git clone https://github.com/Oahiy/PharmaFlow.git
cd PharmaFlow
cp .env.example .env
# 编辑 .env 填入 LLM_API_KEY

docker build -t pharmaflow-sandbox:1 sandbox
docker compose up --build
```

### 常用模型接入配置示例

系统兼容所有支持 Function Calling 的 OpenAI 兼容推理接口，`LLM_CHEAP_MODEL` 与 `LANGFUSE_*` 均为可选项：

| 供应商 | `LLM_BASE_URL` | `LLM_MODEL` 示例 | 备注 |
| --- | --- | --- | --- |
| **DeepSeek（默认）** | `https://api.deepseek.com` | `deepseek-v4-pro` | 自动关闭 thinking；可另配 `LLM_CHEAP_MODEL=deepseek-flash` 降本 |
| **阿里云百炼（Qwen）** | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-max` | 可另配 `LLM_CHEAP_MODEL=qwen-plus` |
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o` | 可另配 `LLM_CHEAP_MODEL=gpt-4o-mini` |
| **OpenRouter** | `https://openrouter.ai/api/v1` | `openai/gpt-4o` | 任意支持强制工具调用的模型 |
| **本地 Ollama** | `http://host.docker.internal:11434/v1` | `qwen2.5:14b` | `LLM_API_KEY=ollama`，数据完全离线 |

### 运行与内存特性说明

- 在 4 GiB Colima 上用已有镜像和索引启动六服务，虚拟机内存的采样峰值约为 **1.10 GiB**；串行运行三条在线端到端用例（临床证据、上传出图、重启 API 后恢复审批）时，采样峰值约为 **1.95 GiB**（取自虚拟机 `/proc/meminfo` 的 `MemTotal - MemAvailable`，约每 0.5 秒采样一次）。
- 镜像构建阶段会自动安装锁定依赖并将 3 个 FastEmbed 模型预置到 `lit-mcp` 镜像内，容器启动无需再次联网下载模型。
- `lit-mcp` 首次启动时会自动构建 Qdrant `kras_evidence` 索引；后续启动直接执行语料 SHA-256、模型名称与点数的严格校验。
- API 在后台对两个长期 MCP 会话探活（10 秒超时、连续失败 3 次判定失效）。运行时失效后，`/health` 和会话入口在进程退出前返回 HTTP 503，API 以非 0 状态退出并由 Compose 自动重启重建连接；已入库的会话和待审批状态均可继续读取。

### 自定义靶点本地证据库入库（可选）

除了直接在线检索任意药物的 PubMed、ClinicalTrials.gov 与 openFDA 外，你还可以用一条命令将自己关心靶点/药物的公开文献、登记表和说明书切块并重建本地 Qdrant 混合检索索引：

```sh
uv run python -m rag.ingest \
  --pubmed-query '"osimertinib"[Title/Abstract] AND "adverse events" AND hasabstract' \
  --max-pubmed 50 \
  --drug osimertinib \
  --nct NCT02296125 \
  --append-builtin \
  --index
```

随后在 `.env` 中设置 `RAG_CHUNKS_PATH=data/corpus/custom_chunks.jsonl` 并重启 `lit-mcp` 即可在 `search_evidence` 中混合检索自定义语料（不影响默认内置语料与离线评测）。

### 三大核心场景交互演示

#### 演示证据检索

> 核查 sotorasib 和 adagrasib 在 NSCLC 三期试验中 ≥3 级治疗相关不良事件的汇总。请在本地证据库查询 CodeBreaK 200 和 KRYSTAL-12 论文，并核对 KRYSTAL-12 登记表 NCT04685135 的严重事件汇总。分开列出两项试验的分子、分母、比例和出处，说明跨试验比较的局限。

展开对话流中的多智能体执行时间轴可实时查看 `Planner` 派发、`search_evidence` 与 `get_trial_adverse_events` 调用及 `Critic` 核查状态；右侧「证据溯源」工作台同步呈现 **Wilson 95% 置信区间森林图** 与跨源口径对比表，点击回答中的任意 `PMID` / `NCT` / `pubmed:*` 溯源胶囊即可展开带数值高亮的原文逐字引句抽屉。

#### 演示代码自愈与图表

点击左栏「新建分析会话」，在「数据集」面板拖拽上传 CSV、点击「粘贴 SMILES」快速导入、下载 CSV 模板，或直接绑定内置 [data/candidates.csv](data/candidates.csv)（50 个 ChEMBL KRAS G12C 候选分子），可同步在右栏分页预览数据表：

> 用默认 Lipinski 和 PAINS 条件筛选本轮上传的数据集，列出通过数。然后用 export_properties 导出性质，把派生数据集 ID 传给 run_python，按 QED 降序取前 10，画 MW–LogP 散点图，保存到 /work/output/mw-logp.png。

右侧「分子沙盒」工作台提供 **RDKit 2D 分子结构卡片网格**与**多列排序筛选表**一键切换（支持点击放大查看单分子描述符与导出 CSV），并可在「沙盒代码与图表」视图查看 `run_python` 自愈轨迹与全屏灯箱放大下载散点图。如需观察自动自愈过程，可在提问中指定首次脚本读取大写列名 `data["QED"]`，Agent 捕获沙盒 `KeyError` traceback 后会自动修正为派生表中的小写列名 `qed` 并重新出图。

#### 演示分子审批与恢复

> 为示例高 LogP 母核 CC(C)(C)c1ccc(-c2ccc(CC)cc2)cc1 枚举最多 5 个 LogP 更低的类似物并排序。等我确认实际 SMILES 后再计算性质和类药性，给出前后对比。

工作流会在 `MolAnalyst` 子图的 `approve_analogs` 节点暂停，右侧自动切至「改造审批」工作台：并列展示母核与各候选类似物的 **RDKit 差异位点高亮 2D 结构**与 **6 维性质对比雷达图**。点击任一候选的「结构对比编辑」将 SMILES 修改为 `COc1ccc(-c2ccc(O)cc2)cc1`（250ms 实时预检合法性与 ΔLogP），按需勾选「保存为靶点长期记忆筛选模板」（如将 KRAS G12C 的 `max_mw` 调为 `620`）后提交：系统随即恢复执行并输出改造前后性质对比表；在左栏「记忆」面板可随时查看、编辑或删除已保存的靶点模板，新建会话分析 KRAS G12C 时 Planner 将自动召回并展示召回提示条。顶栏支持一键将完整会话、临床引句与分子对比表导出为 Markdown 报告。

#### 演示文献和分子并行分析

> 请用 search_evidence 查 sotorasib 的肝毒性证据，给出英文片段、片段 ID 和原文链接。同时计算 CCO 和 CC(=O)O 的分子量与 TPSA，按输入顺序单列结果。

按侧栏显示的会话 ID 在 Langfuse 中检索对应 Session Trace，可直观看到 `LitResearcher` 与 `MolAnalyst` 两个子图分支在时间轴上并行重叠执行（在一次真实 API 实测记录中两分支重叠 5.612 秒），全部完成后再汇聚进入 `Critic` 与 `Reporter`。

---

## 评测体系与实测结果

所有正式任务评测均在 **30 条自建评测用例**（单工具 8、多跳 8、异常自愈 6、冲突核查 5、HITL 3）上执行，主模型与 Judge 为 `deepseek-v4-pro`，辅助抽取与历史摘要模型为 `deepseek-flash`，固定 `temperature=0`、关闭 thinking 模式，`lit-mcp` 全程使用本地 HTTP 录制回放，每次运行使用全新随机 `user_id` 命名空间隔离记忆。完整 SQL 报表与 Trace 链接见 [eval/report.md](eval/report.md)，详细实验过程见 [docs/eval.md](docs/eval.md)。

### 架构与上下文工程消融对比（30 条自建评测，单次运行）

首轮同口径下对四组预设配置各执行单次完整评测（用例摘要 `3a2c122f...`）：

| 评测配置 | 任务成功率 | 工具选择准确率 | 参数合法率 | 技能选择准确率 | 平均输入 token | 平均耗时 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `single-baseline`（单 Agent 基线） | 60.0% | 63.3% | 88.5% | 92.9% | 19,269.1 | 13,399.8 |
| `multi-default`（多智能体 + 压缩 + 按需技能） | 63.3% | 93.3% | 89.7% | 92.9% | 16,686.3 | 18,221.9 |
| `multi-no-compression`（关闭上下文压缩） | 66.7% | 93.3% | 89.7% | 92.9% | 25,840.1 | 19,155.8 |
| `multi-skills-inline`（技能与参考全文常驻内联） | 56.7% | 86.7% | 82.8% | — | 26,212.2 | 20,791.9 |

- **多智能体分工收益**：`multi-default` 的工具选择准确率较单 Agent 基线提升 **+30.0 pp**（93.3% vs 63.3%），且支持单 Agent 不具备的子图级 HITL 审批流。
- **上下文压缩收益**：同时启用字段裁剪、结构化回传与历史摘要后，平均输入 token 较 `multi-no-compression` 降低 **35.4%**（16,686.3 vs 25,840.1）。
- **技能按需加载收益**：将技能正文与参考文件改为全量常驻系统提示词后（`multi-skills-inline`），平均输入 token 增加 **57.1%**（26,212.2 vs 16,686.3），且长上下文干扰导致任务成功率降至 56.7%。

### Bad Case 归因与迭代演进（30 条固定用例，每轮单次运行）

从首轮结果盲抽 6 条样本人工复核，LLM-as-judge 与人工通过结论一致率为 **83.3%（5/6）**；针对唯一一例未披露 `truncated=true` 截断状态的误通过补强 Judge 细则后，锁定用例集不变（`cases_sha256: 7727f48f...`），仅围绕工具 Schema、汇总计数字段、子任务串并行边界与抽取提示词做两轮迭代：

| 迭代轮次（`multi-default`） | 任务成功率 | 工具选择准确率 | 参数合法率 | 技能选择准确率 | 3 轮内自愈恢复率 | 平均 Judge (满分 3) | 平均输入 token | 平均耗时 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 修订前基线（Round 2） | 70.0% (21/30) | 93.3% | 89.7% | 85.7% | 100.0% | 2.64 | 18,322.7 | 19,572.8 |
| 第 1 轮归因修订（Round 3） | 73.3% (22/30) | 90.0% | 93.1% | 85.7% | 100.0% | 3.00 | 21,135.9 | 19,606.4 |
| **第 2 轮归因修订（Round 4）** | **90.0% (27/30)** | **96.7%** | **96.6%** | **92.9%** | **100.0%** | **3.00** | **18,252.6** | **18,236.8** |

- 最新一轮在相同 30 条用例上任务成功率提升 **+20.0 pp**（70.0% → 90.0%），其中 HITL 审批类通过 **3/3（100.0%）**，异常自愈类通过 **6/6（100.0%，3 条含预置报错脚本的用例均在 3 轮内自愈）**，多跳类通过 **7/8（87.5%）**，冲突核查类通过 **4/5（80.0%）**。
- 在独立的 **6 组不良事件冲突核查标注样例**（真冲突、口径差异假冲突、证据缺失各 2 组）上，可比性分类准确率为 **6/6（100%）**。
- 在本机 Docker Desktop 上顺序执行 5 次空脚本基准测试，一次性沙盒容器「创建 + 删除」合计耗时的中位数为 **15.1 ms**，六阶段全流程中位数为 **67.5 ms**。

### 本地证据库检索评测（15 条标注查询）

在 15 条配对标注查询上对比三种检索策略（复核标注后两轮运行逐条指标与 Top-8 排序完全一致）：

| 检索方法 | 查询数 | Recall@8 | MRR |
| --- | ---: | ---: | ---: |
| Dense（`bge-small-en-v1.5`） | 15 | 0.6333 | 0.5217 |
| Hybrid（Dense + `Qdrant/bm25` + RRF） | 15 | 0.8667 | 0.7083 |
| **Hybrid + Cross-Encoder Rerank** | **15** | **0.8667** | **0.7778** |

---

## 项目目录结构

```text
PharmaFlow/
├── agent/                  # LangGraph 编排核心：单/多智能体图、State、上下文压缩、技能注册、持久化与追踪
│   └── evidence/           # 临床不良事件结构化抽取、登记表/说明书解析、口径对齐与 Wilson 区间核查
├── mcp_servers/
│   ├── lit/                # 文献/试验/说明书/混合检索 FastMCP 服务 + HTTP 录制回放层
│   └── chem/               # RDKit 分子性质计算、Lipinski/PAINS 筛选、反应规则枚举与派生集导出
├── rag/                    # 语料拉取切块、自定义靶点入库 CLI (ingest.py)、FastEmbed 与 Qdrant 混合检索
├── sandbox/                # 一次性受限 Python 沙盒镜像 (Dockerfile)、Docker SDK 执行器与图表产物管理
├── skills/                 # 符合 Agent Skills 开放规范的领域技能 (ae-comparability / druglike-screening)
├── api/                    # FastAPI 异步入口、咨询锁、SSE 事件流、会话/模板/数据集 API 与 RDKit SVG 预览
├── web/                    # React + TypeScript + Vite + Tailwind CSS 三栏科研工作台与 Nginx 生产容器
├── eval/                   # 30 条任务评测集、15 条检索标注、6 组冲突样例、Judge、Postgres 建表与报告 SQL
├── data/                   # ChEMBL KRAS G12C 候选分子集、HTTP 录制缓存与本地证据语料分块
├── scripts/                # 模型结构化输出/温度兼容性探针、Docker 沙盒分段耗时基准脚本
├── tests/                  # 分层测试：unit / integration (Postgres + Qdrant) / docker / e2e (Compose 冒烟)
├── Dockerfile              # 多阶段应用镜像构建 (chem-mcp / lit-mcp / api)
├── docker-compose.yml      # 源码本地开发一键编排配置
├── docker-compose.release.yml # 拉取 GHCR 预构建镜像的开箱即用编排配置
└── LICENSE                 # MIT 开源协议
```

---

## 在本地运行

### 本地开发环境启动

使用 Python 3.12 与 `uv`。未配置 `CHEM_MCP_URL` / `LIT_MCP_URL` 时，`api` 默认通过 `stdio` 启动本地 MCP 子进程：

```sh
uv sync --locked
docker compose up -d --wait postgres qdrant
uv run python -m rag.download_models
uv run python -m rag.index --if-needed
docker build -t pharmaflow-sandbox:1 sandbox

# 终端 1：启动多智能体 API（未设置 LLM_CHEAP_MODEL 时自动复用 LLM_MODEL）
AGENT_GRAPH_MODE=multi uv run python -m api.serve

# 终端 2：安装依赖并启动 Web 科研工作台（http://127.0.0.1:8080）
cd web && npm install && npm run dev
```

### 代码检查、测试与评测命令

默认 `pytest` 会自动排除需要容器守护进程的 `docker` 与需要完整在线栈的 `e2e` 标记，单测与集成测试均使用假模型与录制回放数据，无需外部 API Key：

```sh
# 静态检查与 Agent Skills 规范校验
uv run ruff check .
uv run ruff format --check .
uv run skills-ref validate skills/ae-comparability
uv run skills-ref validate skills/druglike-screening

# 单元测试与 Postgres/Qdrant 集成测试
PYTHON_DOTENV_DISABLED=1 uv run --no-env-file pytest tests/unit
PYTHON_DOTENV_DISABLED=1 uv run --no-env-file pytest tests/integration

# 沙盒容器安全隔离测试（断网、OOM、15s 超时、pids_limit、非 root）
uv run --no-env-file pytest -m docker tests/docker

# Compose 六服务栈端到端冒烟测试（含 HITL 暂停后重启 api 容器恢复验证）
uv run --no-env-file pytest -m e2e tests/e2e

# 运行正式评测与生成 SQL 评测报告
uv run python -m eval.run --preset multi-default --tag dev-check
uv run python -m eval.retrieval run
uv run python -m eval.report --output eval/report.md
```

### 在 Claude Code 或 Kiro 中复用技能与 MCP 服务

仓库内的两个技能目录与两个 FastMCP 服务均与编排层解耦，可直接接入任意支持 [Agent Skills](https://agentskills.io/specification) 与 MCP 的客户端（将 `/path/to/PharmaFlow` 替换为本地绝对路径，复制 `skills/*` 至 `.claude/skills/` 或 `.kiro/skills/`）：

```json
{
  "mcpServers": {
    "lit-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/PharmaFlow", "run", "--locked", "--no-env-file", "-m", "mcp_servers.lit.server"],
      "env": {
        "FASTMCP_ENV_FILE": "/dev/null",
        "LIT_MCP_MODE": "replay",
        "LIT_MCP_RECORDINGS_DIR": "data/lit_recordings",
        "QDRANT_URL": "http://127.0.0.1:6333",
        "FASTEMBED_CACHE_PATH": ".cache/fastembed"
      }
    },
    "chem-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/PharmaFlow", "run", "--locked", "--no-env-file", "-m", "mcp_servers.chem.server"],
      "env": { "FASTMCP_ENV_FILE": "/dev/null" }
    }
  }
}
```

---

## 关键设计取舍

- **为什么用 MCP 且保持长期会话**：将文献检索与化学计算封装为独立 FastMCP 服务，使同一套工具可被 LangGraph、MCP Inspector 及第三方 IDE 直接复用。`langchain-mcp-adapters` 的 `get_tools()` 默认每次调用新建会话，在 `stdio` 模式下等同于每次重启子进程并重复加载 FastEmbed 模型（本地实测 `lit-mcp` 冷启动中位数 0.788 s），因此在应用生命周期内通过 `client.session()` 维持每个服务的单一长期会话。
- **为什么拆分为多智能体并配合上下文压缩**：单 Agent 挂载全部跨领域工具时容易混淆工具边界（首轮 30 条评测工具选择准确率仅 63.3%）；拆分为按职责隔离工具集的 `LitResearcher` 与 `MolAnalyst` 后升至 93.3%，代价是平均端到端耗时由 13.4 s 增至 18.2 s。配合字段裁剪、子图结构化回传与按轮次摘要，在保持准确率的同时将平均输入 token 压降 35.4%。
- **为什么 HITL 用动态 `interrupt()` 且放在 `MolAnalyst` 子图内**：静态断点仅适用于调试，节点内 `interrupt()` 可按是否存在改造候选动态触发（中断前保持零副作用以支持节点重跑幂等）。若将审批作为父图下游独立节点，`LitResearcher` 完成后会提前触发一次 `Critic`，审批恢复后又重复触发；将其内聚进 `MolAnalyst` 子图后，父图在所有并行分支真正完结后才执行一次核查，且恢复时无需重跑前序枚举与模型排序。恢复载荷传回人工最终确认的 SMILES 列表而非候选序号，防止重跑顺序变化导致批错分子。
- **为什么统一用 PostgreSQL 并开启严格反序列化**：API 多 worker 或容器重启后，审批恢复请求可能落到新实例上，SQLite 既不支持并发写也无法跨实例共享状态；PostgreSQL 同时承载会话检查点、咨询锁、长期记忆 `Store` 与 `eval` 结果表。同时开启 `LANGGRAPH_STRICT_MSGPACK=true` 并在 State 中使用强类型 Pydantic 标注，阻止反序列化任意 Python 对象带来的代码执行风险。
- **为什么关闭 DeepSeek 的 thinking 模式**：推理模式默认不接受强制 `tool_choice`（导致 `with_structured_output(method="function_calling")` 直接返回 400）、忽略 `temperature=0` 采样固定，且多轮工具调用漏传 `reasoning_content` 即报错。本项目以确定性工具编排与严格结构化输出为核心，显式传入 `extra_body={"thinking": {"type": "disabled"}}` 更稳定可控。
- **为什么将领域规程拆为按需加载的 Agent Skills**：将口径核查与分子筛选的长篇操作说明从常驻系统提示词移入 `SKILL.md` 后，按需加载较全量内联减少约 36% 的输入 token（内联较按需高出 57.1%），同时保持“确定性计算与置信区间逻辑留在 Python 代码、工具调用顺序与结果解释留在技能文档”的清晰职责边界。
- **为什么禁止模型手写 SMILES 并区分错误类型自愈**：LLM 直接生成的 SMILES 常存在价态非法或化学结构不合理问题，改为 RDKit 规则枚举 + 模型排序解释，批量分子全程传递数据集 ID。遇到异常时按根因分流：非法 SMILES 是数据问题，由工具逐条标记；脚本报错用 traceback 修复；超时与 OOM 属于规模问题，提示降维抽样而非原样重试。
- **为什么用录制回放配合数据库 SQL 做评测**：外部接口数据会随时间变动（例如新发表文献或登记表更新），HTTP 录制回放可锁定外部输入，确保指标变化严格归因于代码或提示词改动；将每次运行写入关系表并用 SQL 做窗口差值与回归自连接，比解析散落日志文件更可靠，同时结合 Langfuse Cloud 查看单条 Trace 明细而无需本地维护 6 容器自托管追踪栈。

---

## 安全边界与已知局限

- **Docker Socket 挂载风险与生产替代方案**：在本地 Compose 演示中，`api` 容器通过挂载宿主机 `/var/run/docker.sock` 创建一次性沙盒容器，这在权限模型上等同于向 `api` 授予宿主机 root 等级控制权，且普通 Docker 容器仍与宿主机共享内核。**该配置仅限本地受控环境演示使用**；生产环境应替换为 **gVisor（`runsc`）**、**Firecracker 微虚拟机**，或接入 **E2B** 等独立隔离的远程托管沙盒服务。
- **沙盒磁盘配额限制**：一次性沙盒容器的临时与缓存可写目录（`/tmp`、`/var/tmp`、`/home/sandbox`、`/work/.matplotlib`）均挂载为限额 `tmpfs`，同时通过 `ulimits(fsize=16 MiB)` 封顶单文件大小并默认限制沙盒并发数为 2；输出目录 `/work/output` 因需兼容 Docker `get_archive` 仍位于容器可写层，退出后立即随容器销毁。
- **医学证据比较与抽取边界**：不同药物的非头对头随机对照试验（例如 sotorasib 的 CodeBreaK 200 与 adagrasib 的 KRYSTAL-12）仅作并列证据参考，不能直接外推相对安全性优劣；计算化学描述符亦不等同于体内药代动力学或临床活性。此外，严格的原文逐字引句核验在面对高度缩写或跨句指代的摘要时可能保守丢弃记录（例如留出集 `PMID:36546651` 首次抽取保留 0 条）。
- **评测采样波动与判分偏好**：受限于推理成本，30 条全量对比实验采用 `temperature=0` 单次运行，API 后端的非确定性与 LLM-as-judge 与主模型同源带来的偏好仍可能引入小幅波动；检索评测的 Recall@8 与 MRR 基于人工翻译的英文检索词和候选池标注计算。
- **长会话历史重建开销**：页面刷新时，多智能体模式需扫描该会话已完成轮次的父图检查点以按子任务顺序还原工具调用与图表记录（见 [api/history.py](api/history.py)），读取耗时随单会话轮次增长线性增加。
- **当前剩余 Bad Case**：在最新一轮 30 条评测（27/30 通过）中，剩余 3 例未通过分别为 `C02`（Planner 未置位结构化 `ae_query`）、`M06`（首次 `search_evidence` 查询词仅写论文全称而漏带试验代号 `CodeBreaK`）和 `S01`（`Reporter` 汇总单分子结果时省略了输入 SMILES 原文标识）；另有 `H03` 任务通过但修复预置报错脚本时跳过了 `load_skill` 调用（逐例分析见 [docs/eval.md](docs/eval.md#task-12-对比实验与-bad-case-迭代记录)）。

---

## 开源协议与科研免责声明

- **开源协议**：本项目基于 [MIT License](LICENSE) 开源。
- **Research Use Only（RUO）**：PharmaFlow 生成的临床不良事件对比表、文献引句溯源、计算化学描述符及类似物改造建议**仅供早期药物研发与科研文献辅助参考**，不构成临床诊疗建议、用药决策或监管申报依据。
