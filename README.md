# PharmaFlow

[![CI](https://github.com/Oahiy/PharmaFlow/actions/workflows/ci.yml/badge.svg)](https://github.com/Oahiy/PharmaFlow/actions/workflows/ci.yml)
[![Release Images](https://github.com/Oahiy/PharmaFlow/actions/workflows/release.yml/badge.svg)](https://github.com/Oahiy/PharmaFlow/actions/workflows/release.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)
[![Python 3.12](https://img.shields.io/badge/Python-3.12-3776AB.svg)](pyproject.toml)
[![React 19](https://img.shields.io/badge/Web-React_19_+_TypeScript-0071E3.svg)](web/package.json)

**开源、本地自托管（Local-first）的药物早期研发临床证据核查与分子评估多智能体工作台。**

私有候选分子与分析记录全程保留在本机，配置一个 OpenAI 兼容 API Key（DeepSeek、Qwen、OpenAI、OpenRouter 或本地 Ollama）即可启动。系统内置 **KRAS G12C** 离线语料与候选化合物集用于开箱体验和可复现评测，同时支持**任意药物与靶点**的在线检索、自有分子库导入与自定义本地语料构建。

**目录**：[核心功能](#核心功能) · [界面预览](#界面预览) · [快速开始](#快速开始) · [使用指南与示例](#使用指南与示例) · [系统架构与设计](#系统架构与设计) · [评测结果](#评测结果) · [项目结构](#项目结构) · [在本地运行](#在本地运行) · [安全与局限](#安全边界与已知局限) · [开源协议](#开源协议与免责声明)

**专题文档**：[评测手册](docs/eval.md) · [评测报告](eval/report.md) · [lit-mcp 说明](docs/lit-mcp.md) · [chem-mcp 说明](docs/chem-mcp.md)

---

## 核心功能

| 核心工作流 | 能力说明 |
| --- | --- |
| **临床安全性证据核查** | 联合检索 PubMed 摘要、ClinicalTrials.gov 登记结果与 openFDA 药品说明书；自动识别商品名、分级列头、多试验表与联合方案，动态对齐试验分期与人群，基于 Wilson 95% 置信区间判定跨源冲突并自动补检证据缺口。 |
| **候选分子类药性筛选** | 支持拖拽 CSV、直接粘贴 SMILES 或下载模板导入分子库；由 `chem-mcp`（RDKit）确定性计算描述符并执行可配置 Lipinski 与 PAINS 筛选，开放式统计与绘图在一次性无网 Docker 沙盒中执行并支持最多 3 轮报错自愈。 |
| **人工审批下的分子改造** | 严禁模型手写 SMILES，统一由 RDKit 反应规则枚举降 LogP 类似物并由模型解释性质取舍；通过子图级 `interrupt()` 挂起等待人工勾选或编辑结构，恢复后重算性质并将筛选模板存入长期记忆。 |

- **逐字证据溯源**：右侧检查器实时展示 Wilson 95% CI 森林图、跨源对比表与原始文献/登记表/说明书摘录；点击回答中的 `PMID` / `NCT` / `set_id` 胶囊即可核对带数值高亮的原文引句。
- **跨会话靶点记忆**：按用户隔离持久化“靶点 → Lipinski 阈值 + 默认检索词”模板，后续分析同靶点时由 `Planner` 自动召回。
- **标准协议解耦**：文献与化学工具封装为独立 FastMCP 服务，领域规程符合 [Agent Skills 规范](https://agentskills.io/specification)，可直接复用于 Claude Code 或 Kiro。
- **一键报告导出**：支持单条回复一键复制 Markdown，或将整段会话、证据引句与分子对比表导出为完整 Markdown 研判报告。

---

## 界面预览

**临床安全性跨源核查与 Wilson 95% CI 森林图** —— 在线核查奥希替尼（`osimertinib`）FLAURA（`NCT02296125`）不良事件口径，自动折叠跨试验非查询配对，右侧联动展示森林图与原文溯源：

![临床安全性跨源核查与 Wilson 95% 置信区间森林图](docs/assets/workbench-evidence.jpg)

**人机协同（HITL）分子降 LogP 改造审批台** —— 工作流在 `approve_analogs` 节点挂起，并列展示母核 2D 结构、6 维理化性质雷达图与差异官能团高亮类似物清单，支持实时编辑预检：

![人机协同分子降 LogP 改造审批台](docs/assets/workbench-hitl.jpg)

---

## 快速开始

> **环境要求**：Docker Engine（或 Docker Desktop / Colima，建议分配 **≥ 4 GiB** 内存；Colima 可执行 `colima stop && colima start --memory 4`）以及一个支持 Function Calling 的 OpenAI 兼容 `LLM_API_KEY`。

### 方式一：拉取预构建镜像（推荐，无需本地编译）

```sh
# 1. 下载编排文件与配置模板
curl -fsSLO https://raw.githubusercontent.com/Oahiy/PharmaFlow/main/docker-compose.release.yml
curl -fsSL https://raw.githubusercontent.com/Oahiy/PharmaFlow/main/.env.example -o .env

# 2. 编辑 .env，至少填入 LLM_API_KEY（其他模型配置见下表）

# 3. 拉取镜像并后台启动全部服务
docker compose -f docker-compose.release.yml up -d
```

启动完成后打开浏览器访问：**`http://127.0.0.1:8080`**（后端 API 地址为 `http://127.0.0.1:8000`）。

### 方式二：从源码构建容器启动

```sh
git clone https://github.com/Oahiy/PharmaFlow.git
cd PharmaFlow
cp .env.example .env
# 编辑 .env 填入 LLM_API_KEY

docker build -t pharmaflow-sandbox:1 sandbox
docker compose up -d --build
```

### 模型与可选配置

`LLM_CHEAP_MODEL`（用于 PubMed 摘要抽取与长历史压缩）留空时自动复用 `LLM_MODEL`；未填写 `LANGFUSE_*` 密钥时自动关闭云端追踪：

| 推理服务 | `LLM_BASE_URL` | `LLM_MODEL` 示例 | 可选配置建议 |
| --- | --- | --- | --- |
| **DeepSeek（默认）** | `https://api.deepseek.com` | `deepseek-v4-pro` | 自动关闭 thinking；可配 `LLM_CHEAP_MODEL=deepseek-flash` 降本 |
| **阿里云百炼（Qwen）** | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-max` | 可配 `LLM_CHEAP_MODEL=qwen-plus` |
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o` | 可配 `LLM_CHEAP_MODEL=gpt-4o-mini` |
| **OpenRouter** | `https://openrouter.ai/v1` | `openai/gpt-4o` | 选择支持强制 `tool_choice` 的模型 |
| **本地 Ollama** | `http://host.docker.internal:11434/v1` | `qwen2.5:14b` | `LLM_API_KEY=ollama`，全链路本地离线推理 |

---

## 使用指南与示例

### 演示证据检索

**任意药物在线跨源核查**（默认 `live` 模式直连 PubMed、ClinicalTrials.gov 与 openFDA）：

> 核查奥希替尼（osimertinib）在 EGFR 突变晚期 NSCLC 三期试验 FLAURA（NCT02296125）中的腹泻（diarrhea）和肺炎（pneumonitis）不良事件发生率，对比 PubMed 论文摘要、ClinicalTrials.gov 登记表和 openFDA 说明书分级表的数据口径与差异。

**内置语料库离线检索**（命中内置 `kras_evidence` 混合检索索引与录制回放）：

> 核查 sotorasib 和 adagrasib 在 NSCLC 三期试验中 ≥3 级治疗相关不良事件的汇总。请在本地证据库查询 CodeBreaK 200 和 KRYSTAL-12 论文，并核对 KRYSTAL-12 登记表 NCT04685135 的严重事件汇总。分开列出两项试验的分子、分母、比例和出处，说明跨试验比较的局限。

### 演示代码自愈与图表

在左侧「数据集」面板上传 CSV、点击「粘贴 SMILES」导入，或直接选中内置 `candidates`（[data/candidates.csv](data/candidates.csv)，50 个 ChEMBL 候选分子）：

> 用默认 Lipinski 和 PAINS 条件筛选本轮上传的数据集，列出通过数。然后用 export_properties 导出性质，把派生数据集 ID 传给 run_python，按 QED 降序取前 10，画 MW–LogP 散点图，保存到 /work/output/mw-logp.png。

右侧「分子沙盒」面板支持 **2D 分子结构网格**与**多列排序表**切换，并展示沙盒执行记录与散点图灯箱预览（若在提问中故意要求首次脚本读取大写列名 `data["QED"]`，可直观观察 Agent 根据 `KeyError` traceback 自动修复为 `qed` 的自愈过程）。

### 演示分子审批与恢复

> 为示例高 LogP 母核 CC(C)(C)c1ccc(-c2ccc(CC)cc2)cc1 枚举最多 5 个 LogP 更低的类似物并排序。等我确认实际 SMILES 后再计算性质和类药性，给出前后对比。

工作流在 `approve_analogs` 节点暂停并自动打开右侧「改造审批」台：可勾选候选、点击「结构对比编辑」实时修改 SMILES（250ms 预检化学合法性与 ΔLogP），或勾选保存为靶点长期记忆模板后恢复执行。

### 演示文献和分子并行分析

> 请用 search_evidence 查 sotorasib 的肝毒性证据，给出英文片段、片段 ID 和原文链接。同时计算 CCO 和 CC(=O)O 的分子量与 TPSA，按输入顺序单列结果。

`Planner` 会在同一超步并行派发 `LitResearcher` 与 `MolAnalyst` 两个子图分支，全部完成后汇聚至 `Critic` 与 `Reporter`。

### 自定义靶点本地证据库（可选）

需要将特定靶点或药物沉淀为本地 Qdrant 混合检索语料时，使用 `rag.ingest` 一键拉取切块并建索引：

```sh
uv run python -m rag.ingest \
  --pubmed-query '"osimertinib"[Title/Abstract] AND "adverse events" AND hasabstract' \
  --max-pubmed 50 \
  --drug osimertinib \
  --nct NCT02296125 \
  --append-builtin \
  --index
```

随后在 `.env` 中配置 `RAG_CHUNKS_PATH=data/corpus/custom_chunks.jsonl` 并重启 `lit-mcp`（源码版 `docker-compose.yml` 已只读挂载 `./data/corpus`；预构建版 `docker-compose.release.yml` 按文件内注释挂载至 `/app/data/custom_corpus` 即可）。

### 在 Claude Code 或 Kiro 中复用 MCP 与技能

将 `skills/*` 复制到 `.claude/skills/` 或 `.kiro/skills/`，并在客户端 MCP 配置中接入两个服务（将 `/path/to/PharmaFlow` 替换为本地绝对路径）：

```json
{
  "mcpServers": {
    "lit-mcp": {
      "command": "uv",
      "args": ["--directory", "/path/to/PharmaFlow", "run", "--locked", "--no-env-file", "-m", "mcp_servers.lit.server"],
      "env": {
        "FASTMCP_ENV_FILE": "/dev/null",
        "LIT_MCP_MODE": "live",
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

## 系统架构与设计

### 服务拓扑

```mermaid
flowchart LR
    Browser["浏览器"] --> WEB
    subgraph Compose["Docker Compose 内网"]
        WEB["web · React + Nginx<br/>三栏工作台 / 2D 分子卡片 / 森林图 / 审批台"] -->|"同源反代 HTTP + SSE"| API["api · FastAPI + LangGraph<br/>编排 / 技能加载 / RDKit SVG / 沙盒调度"]
        API -->|"长期 Streamable HTTP 会话"| Lit["lit-mcp<br/>文献 / 试验 / 说明书 / 混合检索"]
        API -->|"长期 Streamable HTTP 会话"| Chem["chem-mcp<br/>RDKit 性质 / 筛选 / 类似物枚举"]
        API -->|"检查点、会话目录与长期记忆"| PG[("PostgreSQL 16")]
        Lit -->|"Dense + BM25 + RRF"| QD[("Qdrant")]
    end
    Lit --> Sources["PubMed · ClinicalTrials.gov · openFDA"]
    API -->|"Docker SDK (put/get_archive)"| Sandbox["一次性 Python 沙盒容器<br/>无网 / 非 root / 512 MiB / 15s"]
    API --> Models["OpenAI 兼容推理端点"]
    API -.-> Traces["Langfuse Cloud (可选)"]
```

- **双模长期 MCP 会话**：本地开发与评测走 `stdio` 子进程，Compose 内网走 `Streamable HTTP`；应用生命周期内通过 `client.session()` 维持长期会话，避免每次工具调用冷启动重复加载嵌入模型（本地实测 `lit-mcp` 冷启动中位数 0.788 s），并由后台探活（10 s 超时、连续 3 次失败退出由 Compose 自愈重启）。
- **最小权限数据卷隔离**：上传目录 `uploads_data` 对 `api` 读写、对 `chem-mcp` 只读；派生性质目录 `derived_data` 对 `chem-mcp` 读写、对 `api` 只读；沙盒通过 archive 流传入指定 CSV 并将 PNG 写入 `artifacts_data`。
- **低资源占用**：镜像预置 3 个 FastEmbed 模型，启动无需联网下载；在 4 GiB Colima 上启动六服务内存峰值约 **1.10 GiB**，串行跑完临床检索、沙盒出图与审批恢复三类端到端任务峰值约 **1.95 GiB**。

### 多智能体编排与子图 HITL 状态机

```mermaid
flowchart TD
    Start["用户请求"] --> Planner["Planner<br/>召回靶点模板 + 生成结构化子任务计划"]
    Planner -->|"Send 并行派发"| Lit["LitResearcher 子图<br/>lit-mcp 检索 + 证据结构化抽取"]
    Planner -->|"Send 并行派发 (最多 1 个)"| React
    Planner -->|"无需工具"| Reporter

    subgraph Mol["MolAnalyst 子图"]
        React["react"] -->|"工具调用"| Tools["tools (chem-mcp / run_python)"]
        Tools --> React
        React -->|"存在类似物候选"| Approve["approve_analogs"]
        React -->|"无审批项"| Finalize["finalize"]
        Approve -->|"interrupt() 挂起检查点"| Paused["等待人工勾选 / 编辑 SMILES"]
        Paused -->|"Command(resume=...)"| Approve
        Approve -->|"RDKit 校验通过"| Recompute["recompute_approved"]
        Recompute --> Finalize
    end

    Lit --> Join{"所有已派发分支完成"}
    Finalize --> Join
    Join -->|"开启 AE 核查"| Review["ReviewAEEvidence<br/>跨分支证据对齐 + Wilson 区间冲突核查"]
    Join -->|"常规任务"| Critic["Critic<br/>结果完整性 + 引用 ID 真实性核查"]
    Review -->|"缺口 / 未解释冲突 / 登记表截断"| Retry["Send 重派补检 (最多 2 轮)"]
    Critic -->|"缺结论 / 未核实引用"| Retry
    Retry --> Lit
    Retry --> React
    Review -->|"通过或达上限"| Reporter["Reporter<br/>输出带出处报告 + 持久化已确认模板"]
    Critic -->|"通过或达上限"| Reporter
```

### 关键工程设计

- **职责隔离与无损上下文压缩**：按领域拆分 `LitResearcher` 与 `MolAnalyst` 后，30 条评测的工具选择准确率从单 Agent 的 **63.3% 升至 96.7%**。配合冗余字段裁剪、openFDA HTML 表格纯文本投影（实测压缩 67.7%–86.2%，保留原始 `artifact` 供确定性解析）、结构化结论回传与按完整工具轮次切分的摘要，平均输入 token 降低 **35.4%**。
- **确定性解析 + 逐字引句核验的 AE 管线**：登记表与说明书 HTML 表由代码确定性解析，PubMed 摘要由轻量模型抽取后强制核对原文引句、数值与口径（无法核实即丢弃）。仅在同试验且药物、剂量、人群、分级与归因一致时用 Wilson 95% CI 判定真冲突。
- **子图级动态 `interrupt()` 与跨实例持久化**：审批内聚在 `MolAnalyst` 子图内，使所有并行分支真正完结后父图才触发一次核查，恢复时无需重跑前序枚举且传回最终 SMILES 列表防重排错位。PostgreSQL 统一承载检查点、咨询锁、长期记忆与评测表，并开启 `LANGGRAPH_STRICT_MSGPACK=true` 杜绝反序列化风险。
- **受限代码沙盒与按根因自愈**：每次 `run_python` 创建一次性容器（无网、非 root `10001:10001`、1 核、512 MiB 禁额外 swap、`pids_limit=64`、`cap_drop=["ALL"]`、`tmpfs` 限额与 16 MiB `fsize` 上限、并发上限 2、超时 15 s；创建+销毁中位数 **15.1 ms**）。非法 SMILES 由 `chem-mcp` 逐条标记，代码报错按 traceback 自愈，超时/OOM 则提示缩小规模而非盲目重试。
- **按需加载 Agent Skills**：常驻提示词仅保留技能简介，按需调用 `load_skill` 与受路径边界保护的 `read_skill_file`，较全量内联节省约 **36%** 输入 token 并避免长上下文干扰。
- **录制回放与 SQL 评测闭环**：`lit-mcp` 支持 `live` / `record` / `replay` 三模式锁定外部 HTTP 响应；评测结果入库 PostgreSQL，通过窗口函数与自连接 SQL 直接产出跨版本回归报告（同时对 DeepSeek 显式关闭 thinking 模式以保障强制 `tool_choice` 与 `temperature=0` 稳定性）。

---

## 评测结果

在 **30 条自建评测集**（单工具 8、多跳 8、异常自愈 6、冲突核查 5、HITL 3；`temperature=0`、`lit-mcp` 录制回放、随机 `user_id` 隔离）上完成架构消融与两轮 Bad Case 归因迭代。完整 SQL 报表与 Trace 见 [eval/report.md](eval/report.md) 与 [docs/eval.md](docs/eval.md)。

### 架构与上下文消融对比（首轮同口径单次运行）

| 评测配置 | 任务成功率 | 工具选择准确率 | 参数合法率 | 技能选择准确率 | 平均输入 token | 平均耗时 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| `single-baseline`（单 Agent 基线） | 60.0% | 63.3% | 88.5% | 92.9% | 19,269.1 | 13,399.8 |
| `multi-default`（多智能体 + 压缩 + 按需技能） | 63.3% | 93.3% | 89.7% | 92.9% | 16,686.3 | 18,221.9 |
| `multi-no-compression`（关闭上下文压缩） | 66.7% | 93.3% | 89.7% | 92.9% | 25,840.1 | 19,155.8 |
| `multi-skills-inline`（技能与参考全文常驻内联） | 56.7% | 86.7% | 82.8% | — | 26,212.2 | 20,791.9 |

### Bad Case 归因迭代（固定 30 条用例，`multi-default`）

盲抽复核校准 Judge（人工一致率 83.3%，补强 `truncated=true` 截断披露细则）后锁定用例集，围绕工具 Schema、子任务串并行边界与抽取提示词迭代两轮：

| 迭代轮次 | 任务成功率 | 工具选择准确率 | 参数合法率 | 技能选择准确率 | 3 轮内自愈率 | 平均 Judge (/3) | 平均输入 token | 平均耗时 (ms) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 修订前基线（Round 2） | 70.0% (21/30) | 93.3% | 89.7% | 85.7% | 100.0% | 2.64 | 18,322.7 | 19,572.8 |
| 第 1 轮修订（Round 3） | 73.3% (22/30) | 90.0% | 93.1% | 85.7% | 100.0% | 3.00 | 21,135.9 | 19,606.4 |
| **第 2 轮修订（Round 4）** | **90.0% (27/30)** | **96.7%** | **96.6%** | **92.9%** | **100.0%** | **3.00** | **18,252.6** | **18,236.8** |

- **专项核查准确率**：HITL 审批类 **3/3（100%）**，异常自愈类 **6/6（100%）**；独立 **6 组不良事件冲突标注样例**（真冲突、口径差异假冲突、证据缺失各 2 组）分类准确率 **6/6（100%）**。
- **本地混合检索评测（15 条标注查询）**：Dense（`bge-small-en-v1.5`）Recall@8 `0.6333` / MRR `0.5217` → Hybrid（Dense + `Qdrant/bm25` + RRF）Recall@8 `0.8667` / MRR `0.7083` → **Hybrid + Cross-Encoder Rerank** Recall@8 **`0.8667`** / MRR **`0.7778`**。

---

## 项目结构

```text
PharmaFlow/
├── agent/                     # LangGraph 编排核心：单/多智能体图、State、上下文压缩、技能加载、持久化与追踪
│   └── evidence/              # 临床不良事件抽取、登记表/说明书解析、动态试验对齐与 Wilson 区间冲突核查
├── mcp_servers/
│   ├── lit/                   # 文献/试验/说明书/混合检索 FastMCP 服务 + HTTP 录制回放层
│   └── chem/                  # RDKit 性质计算、Lipinski/PAINS 筛选、反应规则枚举与派生集导出
├── rag/                       # 语料切块、自定义靶点入库 CLI (ingest.py)、FastEmbed 与 Qdrant 混合检索
├── sandbox/                   # 一次性受限 Python 沙盒镜像、Docker SDK 执行器与图表产物管理
├── skills/                    # 符合 Agent Skills 规范的领域技能 (ae-comparability / druglike-screening)
├── api/                       # FastAPI 异步入口、咨询锁、SSE 事件流、会话/模板/数据集 API 与 RDKit SVG
├── web/                       # React 19 + TypeScript + Vite + Tailwind CSS 三栏工作台与 Nginx 容器配置
├── eval/                      # 30 条任务评测集、15 条检索标注、6 组冲突样例、Judge 与 Postgres 报表 SQL
├── data/                      # 内置候选分子集、HTTP 录制缓存与本地证据语料分块
├── scripts/                   # 模型兼容性探针、AE 抽取校验与沙盒分段耗时基准脚本
├── tests/                     # 分层测试：unit / integration (Postgres + Qdrant) / docker / e2e
├── Dockerfile                 # 多阶段后端镜像构建 (chem-mcp / lit-mcp / api)
├── docker-compose.yml         # 源码本地编排配置
├── docker-compose.release.yml # GHCR 预构建镜像一键编排配置
└── LICENSE                    # MIT 开源协议
```

---

## 在本地运行

### 本地开发模式启动（不使用容器跑 API 与前端）

需安装 Python 3.12、`uv`、Node.js 20+ 与 Docker（仅用于启动 Postgres、Qdrant 和沙盒容器）。未配置 `CHEM_MCP_URL` / `LIT_MCP_URL` 时，`api` 默认通过 `stdio` 拉起本地 MCP 子进程：

```sh
uv sync --locked
docker compose up -d --wait postgres qdrant
uv run python -m rag.download_models
uv run python -m rag.index --if-needed
docker build -t pharmaflow-sandbox:1 sandbox

# 终端 1：启动多智能体后端 API
AGENT_GRAPH_MODE=multi uv run python -m api.serve

# 终端 2：启动前端开发服务器（http://127.0.0.1:8080）
cd web && npm install && npm run dev
```

### 代码检查、测试与评测

单元测试与集成测试全程使用假模型和本地录制回放，无需外部 API Key 或外网连接：

```sh
# 静态检查与 Agent Skills 规范校验
uv run ruff check .
uv run ruff format --check .
uv run skills-ref validate skills/ae-comparability
uv run skills-ref validate skills/druglike-screening

# 后端单元测试与 Postgres/Qdrant 集成测试
PYTHON_DOTENV_DISABLED=1 uv run --no-env-file pytest tests/unit
PYTHON_DOTENV_DISABLED=1 uv run --no-env-file pytest tests/integration

# 前端类型检查、单测与生产构建
cd web && npm run typecheck && npm test && npm run build && cd ..

# 沙盒容器安全隔离测试（断网、OOM、15s 超时、pids_limit、非 root、tmpfs/fsize 磁盘限额）
uv run --no-env-file pytest -m docker tests/docker

# Compose 全栈端到端冒烟测试（含 HITL 暂停后重启 api 容器恢复验证）
uv run --no-env-file pytest -m e2e tests/e2e

# 运行正式评测与生成 SQL 报告
uv run python -m eval.run --preset multi-default --tag dev-check
uv run python -m eval.retrieval run
uv run python -m eval.report --output eval/report.md
```

---

## 安全边界与已知局限

- **Docker Socket 权限边界**：Compose 中 `api` 容器通过挂载 `/var/run/docker.sock` 调度一次性沙盒容器，仅适用于**本机或受控内网自托管环境**；多租户公网环境应替换为 `gVisor (runsc)`、Firecracker 微虚拟机或独立远程沙盒服务。
- **沙盒磁盘配额保护**：沙盒容器的 `/tmp`、`/var/tmp`、`/home/sandbox`、`/work/.matplotlib` 均挂载为限额 `tmpfs`，单文件大小由 `ulimits(fsize=16 MiB)` 封顶且并发上限为 2；`/work/output` 位于容器可写层以支持 `get_archive` 提取图表，容器退出后立即销毁。
- **临床与计算化学解释边界**：跨试验非头对头数据仅作并列参考，不可直接外推相对风险；RDKit 理化描述符不等同于体内药代动力学或临床活性；严格逐字引句核验对高度缩写或跨句指代的摘要可能保守丢弃记录。
- **长会话读取与剩余评测误差**：页面刷新时需扫描该会话已完成轮次的父图检查点还原工具历史（[api/history.py](api/history.py)），耗时随单会话轮次线性增长；30 条评测最新一轮仍有 3 例未通过（`C02`、`M06`、`S01`，逐例归因见 [docs/eval.md](docs/eval.md#task-12-对比实验与-bad-case-迭代记录)）。

---

## 开源协议与免责声明

- **开源协议**：基于 [MIT License](LICENSE) 开源。
- **Research Use Only（RUO）**：PharmaFlow 生成的临床不良事件对比表、文献引句溯源、计算化学描述符及类似物改造建议**仅供早期药物研发与科研文献辅助参考**，不构成临床诊疗建议、用药决策或监管申报依据。
