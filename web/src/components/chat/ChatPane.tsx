import {
  AlertTriangle,
  ArrowDown,
  ArrowUpRight,
  BookOpen,
  Code2,
  Database,
  FlaskConical,
  GitBranch,
  Sparkles,
} from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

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
    title: "临床安全性跨源核查（在线）",
    subtitle: "跨 PubMed、ClinicalTrials.gov 与 openFDA 核查奥希替尼 FLAURA 不良事件口径",
    icon: BookOpen,
    accentClass: "bg-[var(--accent-soft)] text-[var(--accent)]",
    datasetId: null,
    prompt:
      "核查奥希替尼（osimertinib）在 EGFR 突变晚期 NSCLC 三期试验 FLAURA（NCT02296125）中的腹泻（diarrhea）和肺炎（pneumonitis）不良事件发生率，对比 PubMed 论文摘要、ClinicalTrials.gov 登记表和 openFDA 说明书分级表的数据口径与差异。",
  },
  {
    title: "类药性筛选与沙盒出图",
    subtitle: "对内置 50 个 KRAS 候选分子执行 Lipinski/PAINS 并绘制散点图",
    icon: Code2,
    accentClass: "bg-[var(--chem-soft)] text-[var(--chem)]",
    datasetId: "candidates",
    prompt:
      "用默认 Lipinski 和 PAINS 条件筛选本轮数据集，列出通过数。然后用 export_properties 导出性质，把派生数据集 ID 传给 run_python，按 QED 降序取前 10，画 MW–LogP 散点图，保存到 /work/output/mw-logp.png。",
  },
  {
    title: "人机协同分子降 LogP 改造",
    subtitle: "RDKit 规则枚举类似物 → HITL 暂停等待人工编辑与审批",
    icon: FlaskConical,
    accentClass: "bg-[var(--warn-soft)] text-[var(--warn)]",
    datasetId: null,
    prompt:
      "为示例高 LogP 母核 CC(C)(C)c1ccc(-c2ccc(CC)cc2)cc1 枚举最多 5 个 LogP 更低的类似物并排序。等我确认实际 SMILES 后再计算性质和类药性，给出前后对比。",
  },
  {
    title: "文献与分子双分支并行",
    subtitle: "同时派发 LitResearcher 与 MolAnalyst 并行核查证据与计算描述符",
    icon: GitBranch,
    accentClass: "bg-[var(--accent-soft)] text-[var(--accent)]",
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
  const pinnedToBottomRef = useRef(true);
  const [showScrollPill, setShowScrollPill] = useState(false);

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

  const scrollToBottom = useCallback((smooth = false) => {
    const el = scrollRef.current;
    if (!el) {
      return;
    }
    pinnedToBottomRef.current = true;
    setShowScrollPill(false);
    el.scrollTo({
      top: el.scrollHeight,
      behavior: smooth ? "smooth" : "auto",
    });
  }, []);

  const handleScroll = useCallback(() => {
    const el = scrollRef.current;
    if (!el) {
      return;
    }
    const distance = el.scrollHeight - el.scrollTop - el.clientHeight;
    const nearBottom = distance < 72;
    pinnedToBottomRef.current = nearBottom;
    setShowScrollPill(!nearBottom);
  }, []);

  // Always start pinned to bottom when switching sessions or initiating a new message.
  useEffect(() => {
    pinnedToBottomRef.current = true;
    setShowScrollPill(false);
    const el = scrollRef.current;
    if (el) {
      el.scrollTop = el.scrollHeight;
    }
  }, [threadId, liveRun?.userMessage]);

  // Follow streaming output only when user hasn't scrolled up to read history.
  useEffect(() => {
    const el = scrollRef.current;
    if (!el) {
      return;
    }
    if (pinnedToBottomRef.current) {
      el.scrollTop = el.scrollHeight;
    }
  }, [
    items.length,
    liveRun?.streamedText,
    liveRun?.activeNode,
    liveRun?.phase,
    liveRun?.branchOrder.length,
  ]);

  const showWelcome =
    items.length === 0 &&
    liveRun === null &&
    !threadLoading &&
    threadError === null;

  return (
    <section className="relative flex h-full flex-col bg-[var(--bg-grouped)]">
      <div
        ref={scrollRef}
        onScroll={handleScroll}
        className="min-h-0 flex-1 overflow-y-auto px-5 pb-4 pt-6"
      >
        <div className="mx-auto max-w-3xl space-y-4">
          {threadError !== null && (
            <div className="rounded-2xl border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] px-4 py-3 text-xs text-[var(--danger)]">
              读取会话失败：{threadError}
            </div>
          )}

          {showWelcome && (
            <div className="py-8">
              <div className="mb-8 text-center">
                <div className="mx-auto mb-4 flex h-13 w-13 items-center justify-center rounded-[16px] bg-gradient-to-b from-[#198BFF] to-[#0071E3] text-white shadow-[0_8px_22px_-4px_rgba(0,113,227,0.42),inset_0_1px_0_rgba(255,255,255,0.3)]">
                  <Sparkles className="h-6 w-6 stroke-[2]" />
                </div>
                <h1 className="text-[22px] font-semibold tracking-[-0.024em] text-[var(--text-primary)]">
                  PharmaFlow 早期研发智能工作台
                </h1>
                <p className="mx-auto mt-2 max-w-lg text-[13px] leading-relaxed text-[var(--text-secondary)]">
                  面向药物早期研发，将多源临床安全性口径核查、RDKit 类药性筛选与隔离沙盒绘图、以及人工审批下的分子改造整合于同一科研画布（内置 KRAS G12C 示例，支持任意药物在线检索与自有分子库导入）。
                </p>
              </div>

              <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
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
                      className="apple-card-interactive group flex flex-col justify-between rounded-2xl p-4 text-left"
                    >
                      <div>
                        <div className="flex items-center justify-between gap-2">
                          <div className="flex items-center gap-2.5">
                            <div
                              className={`flex h-8 w-8 items-center justify-center rounded-[10px] ${example.accentClass}`}
                            >
                              <Icon className="h-4 w-4" />
                            </div>
                            <span className="text-[13px] font-semibold tracking-[-0.01em] text-[var(--text-primary)] transition-colors group-hover:text-[var(--accent)]">
                              {example.title}
                            </span>
                          </div>
                          <ArrowUpRight className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)] opacity-0 transition group-hover:translate-x-0.5 group-hover:-translate-y-0.5 group-hover:opacity-100" />
                        </div>
                        <p className="mt-2.5 text-[11.5px] leading-relaxed text-[var(--text-secondary)]">
                          {example.subtitle}
                        </p>
                      </div>

                      {example.datasetId !== null && (
                        <div className="mt-3">
                          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--chem-soft)] px-2 py-0.5 font-mono text-[10px] font-medium text-[var(--chem)]">
                            <Database className="h-2.5 w-2.5" />
                            自动挂载 {example.datasetId}
                          </span>
                        </div>
                      )}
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
            <div className="apple-card flex items-center justify-between gap-3 rounded-2xl border-[var(--warn-vivid)]/35 bg-[var(--warn-soft)] px-4 py-3 text-xs text-[var(--text-primary)]">
              <div className="flex items-center gap-2.5">
                <AlertTriangle className="h-4 w-4 shrink-0 text-[var(--warn)]" />
                <span>
                  当前会话有待处理的<strong>分子改造审批</strong>，请在右侧检查器勾选或编辑 SMILES 后恢复执行。
                </span>
              </div>
              <button
                type="button"
                onClick={onOpenApproval}
                className="shrink-0 rounded-full bg-[var(--warn-vivid)] px-3.5 py-1.5 text-xs font-semibold text-white shadow-xs transition hover:opacity-95 active:scale-95"
              >
                打开审批台
              </button>
            </div>
          )}

          {!hasPendingApproval &&
            pendingNodes.length > 0 &&
            liveRun === null && (
              <div className="rounded-2xl border border-[var(--accent)]/20 bg-[var(--accent-soft)] px-4 py-2.5 text-xs text-[var(--accent)]">
                上一轮尚未结束（待执行节点：{pendingNodes.join("、")}），发送新消息时系统将自动恢复上一轮检查点。
              </div>
            )}

          {liveRun !== null && threadId !== null && (
            <div className="space-y-3.5">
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

      {/* Floating Scroll-to-Bottom Pill when user scrolls up */}
      {showScrollPill && (
        <div className="pointer-events-none absolute inset-x-0 bottom-28 z-20 flex justify-center">
          <button
            type="button"
            onClick={() => scrollToBottom(true)}
            className="apple-glass apple-pill-animate pointer-events-auto inline-flex items-center gap-1.5 rounded-full border border-[var(--border-strong)] px-3.5 py-1.5 text-xs font-medium text-[var(--text-primary)] shadow-[var(--shadow-card-hover)] transition hover:text-[var(--accent)] active:scale-95"
          >
            {isRunning && (
              <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[var(--accent)]" />
            )}
            <span>{isRunning ? "实时输出中 · 回到底部" : "回到底部"}</span>
            <ArrowDown className="h-3.5 w-3.5" />
          </button>
        </div>
      )}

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
            ? "请先在右侧检查器完成待处理的分子改造审批..."
            : null
        }
        onSubmit={onSend}
        onStop={onStop}
      />
    </section>
  );
}
