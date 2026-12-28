import {
  AlertTriangle,
  BookOpen,
  Code2,
  FlaskConical,
  GitBranch,
  Sparkles,
} from "lucide-react";
import { useEffect, useMemo, useRef } from "react";

import {
  filterHistoryDuringLiveRun,
  type LiveRunState,
} from "../../lib/streamReducer.ts";
import type {
  AIHistoryMessage,
  HistoryMessage,
  ThreadState,
  ToolHistoryMessage,
} from "../../types/api.ts";
import { AgentTimeline } from "./AgentTimeline.tsx";
import { Composer } from "./Composer.tsx";
import {
  AssistantMessageBubble,
  contentToText,
  HistoryToolGroup,
  UserMessageBubble,
  type HistoryToolExchange,
} from "./MessageBubble.tsx";

interface ChatPaneProps {
  threadId: string | null;
  threadState: ThreadState | undefined;
  threadLoading: boolean;
  threadError: string | null;
  liveRun: LiveRunState | null;
  isRunning: boolean;
  draft: string;
  onDraftChange: (value: string) => void;
  selectedDatasetId: string | null;
  onSelectDataset: (datasetId: string | null) => void;
  maxSteps: number;
  onChangeMaxSteps: (steps: number) => void;
  onSend: () => void;
  onStop: () => void;
  onSelectCitation: (citationId: string) => void;
  onOpenApproval: () => void;
}

const EXAMPLE_PROMPTS = [
  {
    title: "临床安全性跨源核查",
    subtitle: "对比 CodeBreaK 200 与 KRYSTAL-12 ≥3 级 TRAE 口径",
    icon: BookOpen,
    datasetId: null,
    prompt:
      "核查 sotorasib 和 adagrasib 在 NSCLC 三期试验中 ≥3 级治疗相关不良事件的汇总。请在本地证据库查询 CodeBreaK 200 和 KRYSTAL-12 论文，并核对 KRYSTAL-12 登记表 NCT04685135 的严重事件汇总。分开列出两项试验的分子、分母、比例和出处，说明跨试验比较的局限。",
  },
  {
    title: "类药性筛选与沙盒出图",
    subtitle: "对内置 50 个 KRAS 候选分子执行 Lipinski/PAINS 并绘制散点图",
    icon: Code2,
    datasetId: "candidates",
    prompt:
      "用默认 Lipinski 和 PAINS 条件筛选本轮数据集，列出通过数。然后用 export_properties 导出性质，把派生数据集 ID 传给 run_python，按 QED 降序取前 10，画 MW–LogP 散点图，保存到 /work/output/mw-logp.png。",
  },
  {
    title: "人机协同分子降 LogP 改造",
    subtitle: "RDKit 规则枚举类似物 → HITL 暂停等待人工编辑与审批",
    icon: FlaskConical,
    datasetId: null,
    prompt:
      "为示例高 LogP 母核 CC(C)(C)c1ccc(-c2ccc(CC)cc2)cc1 枚举最多 5 个 LogP 更低的类似物并排序。等我确认实际 SMILES 后再计算性质和类药性，给出前后对比。",
  },
  {
    title: "文献与分子双分支并行",
    subtitle: "同时派发 LitResearcher 与 MolAnalyst 并行核查与计算",
    icon: GitBranch,
    datasetId: null,
    prompt:
      "请用 search_evidence 查 sotorasib 的肝毒性证据，给出英文片段、片段 ID 和原文链接。同时计算 CCO 和 CC(=O)O 的分子量与 TPSA，按输入顺序单列结果。",
  },
];

type DisplayItem =
  | { kind: "human"; key: string; content: string }
  | { kind: "assistant"; key: string; content: string }
  | { kind: "tools"; key: string; exchange: HistoryToolExchange };

function buildDisplayItems(
  messages: HistoryMessage[],
  pending: boolean,
): DisplayItem[] {
  const items: DisplayItem[] = [];
  let pendingTools: HistoryToolExchange | null = null;

  const flushTools = (key: string) => {
    if (pendingTools !== null) {
      items.push({ kind: "tools", key, exchange: pendingTools });
      pendingTools = null;
    }
  };

  messages.forEach((message, index) => {
    if (message.role === "human") {
      flushTools(`tools-before-${index}`);
      items.push({
        kind: "human",
        key: `human-${index}`,
        content: contentToText(message.content),
      });
      return;
    }

    if (message.role === "ai") {
      const ai = message as AIHistoryMessage;
      const hasCalls =
        ai.tool_calls.length > 0 || ai.invalid_tool_calls.length > 0;
      if (hasCalls) {
        if (pendingTools === null) {
          pendingTools = { calls: [...ai.tool_calls], results: [] };
        } else {
          pendingTools.calls.push(...ai.tool_calls);
        }
        return;
      }
      flushTools(`tools-before-ai-${index}`);
      const text = contentToText(ai.content);
      if (text.trim()) {
        items.push({ kind: "assistant", key: `ai-${index}`, content: text });
      }
      return;
    }

    const tool = message as ToolHistoryMessage;
    const lastInTurn =
      index + 1 === messages.length
        ? !pending
        : messages[index + 1].role === "human";

    if (pendingTools === null) {
      pendingTools = { calls: [], results: [tool] };
    } else {
      pendingTools.results.push(tool);
    }

    if (lastInTurn && tool.status === "error") {
      flushTools(`tools-end-${index}`);
      items.push({
        kind: "assistant",
        key: `tool-cap-${index}`,
        content: contentToText(tool.content),
      });
    }
  });

  flushTools("tools-tail");
  return items;
}

export function ChatPane({
  threadId,
  threadState,
  threadLoading,
  threadError,
  liveRun,
  isRunning,
  draft,
  onDraftChange,
  selectedDatasetId,
  onSelectDataset,
  maxSteps,
  onChangeMaxSteps,
  onSend,
  onStop,
  onSelectCitation,
  onOpenApproval,
}: ChatPaneProps) {
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const hasPendingApproval = Boolean(
    threadState?.pending_approval || liveRun?.pendingApproval,
  );
  const pendingNodes = threadState?.next_nodes ?? [];
  const visibleMessages = useMemo(
    () =>
      filterHistoryDuringLiveRun(
        threadState?.messages ?? [],
        Boolean(threadState?.incomplete_turn),
        liveRun,
      ),
    [liveRun, threadState?.incomplete_turn, threadState?.messages],
  );
  const items = useMemo(
    () =>
      buildDisplayItems(
        visibleMessages,
        pendingNodes.length > 0 || Boolean(threadState?.incomplete_turn),
      ),
    [pendingNodes.length, threadState?.incomplete_turn, visibleMessages],
  );

  useEffect(() => {
    const el = scrollRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [items.length, liveRun?.streamedText, liveRun?.activeNode, liveRun?.phase]);

  const showWelcome =
    items.length === 0 && liveRun === null && !threadLoading && threadError === null;

  return (
    <section className="flex h-full flex-col bg-[var(--bg-canvas)]">
      <div ref={scrollRef} className="min-h-0 flex-1 overflow-y-auto px-4 py-5">
        <div className="mx-auto max-w-3xl space-y-4">
          {threadError !== null && (
            <div className="rounded-xl border border-rose-500/35 bg-[var(--danger-soft)] px-4 py-3 text-xs text-rose-800 dark:text-rose-200">
              读取会话失败：{threadError}
            </div>
          )}

          {showWelcome && (
            <div className="py-6">
              <div className="mb-6 text-center">
                <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-indigo-600 text-white shadow-sm">
                  <Sparkles className="h-5 w-5" />
                </div>
                <h1 className="text-lg font-semibold tracking-tight text-[var(--text-primary)]">
                  PharmaFlow 药物早期研发多智能体工作台
                </h1>
                <p className="mx-auto mt-1.5 max-w-lg text-xs leading-relaxed text-[var(--text-secondary)]">
                  围绕 KRAS G12C 靶点，串联多源临床安全性口径核查、RDKit 类药性筛选与隔离沙盒绘图、以及人工审批下的分子降 LogP 改造闭环。
                </p>
              </div>

              <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
                {EXAMPLE_PROMPTS.map((example) => {
                  const Icon = example.icon;
                  return (
                    <button
                      key={example.title}
                      type="button"
                      onClick={() => {
                        onDraftChange(example.prompt);
                        onSelectDataset(example.datasetId);
                      }}
                      className="group rounded-2xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-3.5 text-left transition hover:border-[var(--accent)] hover:shadow-xs"
                    >
                      <div className="flex items-center gap-2">
                        <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--accent-soft)] text-[var(--accent)]">
                          <Icon className="h-4 w-4" />
                        </div>
                        <span className="text-xs font-semibold text-[var(--text-primary)] group-hover:text-[var(--accent)]">
                          {example.title}
                        </span>
                      </div>
                      <p className="mt-2 text-[11px] leading-relaxed text-[var(--text-secondary)]">
                        {example.subtitle}
                      </p>
                    </button>
                  );
                })}
              </div>
            </div>
          )}

          {threadId !== null &&
            items.map((item) => {
              if (item.kind === "human") {
                return (
                  <UserMessageBubble key={item.key} content={item.content} />
                );
              }
              if (item.kind === "tools") {
                return (
                  <HistoryToolGroup
                    key={item.key}
                    threadId={threadId}
                    exchange={item.exchange}
                  />
                );
              }
              return (
                <AssistantMessageBubble
                  key={item.key}
                  text={item.content}
                  onSelectCitation={onSelectCitation}
                />
              );
            })}

          {hasPendingApproval && liveRun === null && (
            <div className="flex items-center justify-between gap-3 rounded-2xl border border-amber-500/35 bg-[var(--warn-soft)] px-4 py-3 text-xs text-amber-900 dark:text-amber-200">
              <div className="flex items-center gap-2">
                <AlertTriangle className="h-4 w-4 shrink-0 text-amber-600" />
                <span>
                  当前会话有待处理的<strong>分子改造审批</strong>，请在右侧工作台勾选或编辑 SMILES 后恢复执行。
                </span>
              </div>
              <button
                type="button"
                onClick={onOpenApproval}
                className="shrink-0 rounded-lg bg-amber-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-amber-700"
              >
                打开审批台
              </button>
            </div>
          )}

          {!hasPendingApproval &&
            pendingNodes.length > 0 &&
            liveRun === null && (
              <div className="rounded-xl border border-indigo-500/25 bg-[var(--accent-soft)] px-3.5 py-2.5 text-xs text-indigo-800 dark:text-indigo-200">
                上一轮尚未结束（待执行节点：{pendingNodes.join("、")}），发送新消息时系统将自动先恢复上一轮检查点。
              </div>
            )}

          {liveRun !== null && threadId !== null && (
            <div className="space-y-3">
              {liveRun.userMessage !== null && (
                <UserMessageBubble
                  content={
                    liveRun.datasetId !== null
                      ? `${liveRun.userMessage}\n\n本轮候选分子数据集 dataset_id：${liveRun.datasetId}`
                      : liveRun.userMessage
                  }
                />
              )}

              <AgentTimeline
                threadId={threadId}
                liveRun={liveRun}
                onOpenApproval={onOpenApproval}
              />

              {(liveRun.streamedText || liveRun.finalResponse) && (
                <AssistantMessageBubble
                  text={liveRun.finalResponse ?? liveRun.streamedText}
                  streaming={liveRun.phase === "running"}
                  onSelectCitation={onSelectCitation}
                />
              )}
            </div>
          )}
        </div>
      </div>

      <Composer
        value={draft}
        onChange={onDraftChange}
        selectedDatasetId={selectedDatasetId}
        onClearDataset={() => onSelectDataset(null)}
        maxSteps={maxSteps}
        onChangeMaxSteps={onChangeMaxSteps}
        isRunning={isRunning}
        disabled={threadId === null || hasPendingApproval}
        disabledHint={
          hasPendingApproval
            ? "请先在右侧工作台完成待处理的分子改造审批..."
            : null
        }
        onSubmit={onSend}
        onStop={onStop}
      />
    </section>
  );
}
