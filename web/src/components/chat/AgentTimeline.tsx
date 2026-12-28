import {
  AlertTriangle,
  BookmarkCheck,
  BookOpen,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Code2,
  FlaskConical,
  GitBranch,
  Loader2,
  ShieldAlert,
  ShieldCheck,
  Sparkles,
  Wrench,
} from "lucide-react";
import { useState } from "react";

import { api } from "../../lib/api.ts";
import { cn } from "../../lib/cn.ts";
import type {
  LiveBranchState,
  LiveRunState,
  LiveToolExecution,
} from "../../lib/streamReducer.ts";

interface AgentTimelineProps {
  threadId: string;
  liveRun: LiveRunState;
  onOpenApproval?: () => void;
}

function extractPythonRequest(
  args: Record<string, unknown> | undefined,
): { code: string; datasetIds: string[] } | null {
  if (!args || typeof args.request !== "object" || args.request === null) {
    return null;
  }
  const req = args.request as Record<string, unknown>;
  if (typeof req.code !== "string") {
    return null;
  }
  const datasetIds = Array.isArray(req.dataset_ids)
    ? req.dataset_ids.filter((item): item is string => typeof item === "string")
    : [];
  return { code: req.code, datasetIds };
}

function ToolRow({
  threadId,
  tool,
}: {
  threadId: string;
  tool: LiveToolExecution;
}) {
  const [open, setOpen] = useState(
    tool.status === "error" || tool.toolName === "run_python",
  );
  const py =
    tool.toolName === "run_python" ? extractPythonRequest(tool.args) : null;
  const isSkill =
    tool.toolName === "load_skill" || tool.toolName === "read_skill_file";

  return (
    <div className="overflow-hidden rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] text-xs">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-3 py-1.75 text-left transition hover:bg-[var(--bg-subtle)]/70"
      >
        <div className="flex min-w-0 items-center gap-1.5">
          {tool.status === "running" ? (
            <Loader2 className="h-3.5 w-3.5 shrink-0 animate-spin text-[var(--accent)]" />
          ) : tool.status === "success" ? (
            <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[var(--chem-vivid)]" />
          ) : (
            <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[var(--danger-vivid)]" />
          )}
          {py !== null ? (
            <Code2 className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
          ) : isSkill ? (
            <Sparkles className="h-3.5 w-3.5 shrink-0 text-[var(--warn-vivid)]" />
          ) : (
            <Wrench className="h-3 w-3 shrink-0 text-[var(--text-muted)]" />
          )}
          <span className="truncate font-mono font-medium text-[var(--text-primary)]">
            {tool.toolName}
          </span>
          {tool.files && tool.files.length > 0 && (
            <span className="rounded-full bg-[var(--chem-soft)] px-2 py-0.25 text-[10px] font-medium text-[var(--chem)]">
              {tool.files.length} 张图表
            </span>
          )}
        </div>
        {open ? (
          <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
        ) : (
          <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
        )}
      </button>

      {open && (
        <div className="space-y-2 border-t border-[var(--border-default)] bg-[var(--bg-canvas)]/65 p-2.5">
          {tool.rawArgs !== undefined ? (
            <div>
              <div className="mb-1 text-[10px] font-medium text-[var(--danger)]">
                无法解析的参数
              </div>
              <pre className="overflow-x-auto rounded-lg bg-[var(--bg-subtle)] p-2 font-mono text-[11px]">
                {String(tool.rawArgs)}
              </pre>
            </div>
          ) : py !== null ? (
            <div className="space-y-1.5">
              {py.datasetIds.length > 0 && (
                <div className="flex flex-wrap items-center gap-1 text-[10px] text-[var(--text-muted)]">
                  <span>输入数据集：</span>
                  {py.datasetIds.map((id) => (
                    <span
                      key={id}
                      className="rounded-md bg-[var(--bg-subtle)] px-1.5 py-0.5 font-mono text-[var(--text-primary)]"
                    >
                      {id}
                    </span>
                  ))}
                </div>
              )}
              <pre className="max-h-56 overflow-auto rounded-lg border border-[var(--border-default)] bg-[var(--bg-subtle)] p-2.5 font-mono text-[11px] leading-relaxed text-[var(--text-primary)]">
                {py.code}
              </pre>
            </div>
          ) : tool.args ? (
            <pre className="max-h-40 overflow-auto rounded-lg bg-[var(--bg-subtle)] p-2.5 font-mono text-[11px] text-[var(--text-secondary)]">
              {JSON.stringify(tool.args, null, 2)}
            </pre>
          ) : null}

          {tool.output !== undefined && (
            <pre
              className={cn(
                "max-h-44 overflow-auto whitespace-pre-wrap break-all rounded-lg p-2.5 font-mono text-[11px]",
                tool.status === "error"
                  ? "border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] text-[var(--danger)]"
                  : "bg-[var(--bg-subtle)] text-[var(--text-secondary)]",
              )}
            >
              {tool.output.length > 600
                ? `${tool.output.slice(0, 600)}…`
                : tool.output}
            </pre>
          )}

          {tool.files && tool.files.length > 0 && (
            <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
              {tool.files.map((file) => (
                <figure
                  key={file.artifact_id}
                  className="overflow-hidden rounded-xl border border-[var(--border-default)] bg-white p-2"
                >
                  <img
                    src={api.artifactUrl(threadId, file.artifact_id)}
                    alt={file.filename}
                    className="max-h-56 w-full object-contain"
                  />
                  <figcaption className="mt-1 truncate px-1 font-mono text-[10px] text-[#515154]">
                    {file.filename}
                  </figcaption>
                </figure>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function BranchCard({
  threadId,
  branch,
}: {
  threadId: string;
  branch: LiveBranchState;
}) {
  const isLit = branch.kind === "lit";
  return (
    <div className="rounded-2xl border border-[var(--border-default)] bg-[var(--bg-canvas)]/75 p-3">
      <div className="flex items-center justify-between gap-2">
        <div className="flex min-w-0 items-center gap-1.5">
          {isLit ? (
            <BookOpen className="h-3.5 w-3.5 shrink-0 text-[var(--accent)]" />
          ) : (
            <FlaskConical className="h-3.5 w-3.5 shrink-0 text-[var(--chem)]" />
          )}
          <span className="font-mono text-xs font-semibold text-[var(--text-primary)]">
            {branch.subtaskId}
          </span>
          <span
            className={cn(
              "rounded-full px-2 py-0.25 text-[10px] font-medium",
              isLit
                ? "bg-[var(--accent-soft)] text-[var(--accent)]"
                : "bg-[var(--chem-soft)] text-[var(--chem)]",
            )}
          >
            {isLit ? "LitResearcher" : "MolAnalyst"}
          </span>
        </div>

        <span className="inline-flex items-center gap-1 text-[11px] text-[var(--text-muted)]">
          {branch.status === "running" && (
            <Loader2 className="h-3 w-3 animate-spin text-[var(--accent)]" />
          )}
          {branch.status === "done" && (
            <CheckCircle2 className="h-3 w-3 text-[var(--chem-vivid)]" />
          )}
          {branch.status === "awaiting_approval" && (
            <AlertTriangle className="h-3 w-3 text-[var(--warn-vivid)]" />
          )}
          <span>{branch.activeNode}</span>
        </span>
      </div>

      {branch.goal !== null && (
        <p className="mt-1.5 text-[11.5px] leading-relaxed text-[var(--text-secondary)]">
          {branch.goal}
        </p>
      )}

      {branch.tools.length > 0 && (
        <div className="mt-2.5 space-y-1.5">
          {branch.tools.map((tool) => (
            <ToolRow key={tool.toolCallId} threadId={threadId} tool={tool} />
          ))}
        </div>
      )}
    </div>
  );
}

export function AgentTimeline({
  threadId,
  liveRun,
  onOpenApproval,
}: AgentTimelineProps) {
  const [expanded, setExpanded] = useState(true);

  const phaseLabel =
    liveRun.phase === "running"
      ? `${liveRun.recovering ? "恢复上一轮 · " : ""}${liveRun.activeNode ?? "正在初始化执行..."}`
      : liveRun.phase === "awaiting_approval"
        ? "等待人工分子改造审批"
        : liveRun.phase === "cancelled"
          ? "已中止当前运行"
          : liveRun.phase === "error"
            ? "执行出错"
            : "多智能体协同执行完成";

  return (
    <div className="apple-card overflow-hidden rounded-2xl">
      <button
        type="button"
        onClick={() => setExpanded((v) => !v)}
        className="flex w-full items-center justify-between gap-2 px-4 py-2.75 text-left transition hover:bg-[var(--bg-subtle)]/55"
      >
        <div className="flex min-w-0 items-center gap-2">
          {liveRun.phase === "running" ? (
            <Loader2 className="h-4 w-4 shrink-0 animate-spin text-[var(--accent)]" />
          ) : liveRun.phase === "awaiting_approval" ? (
            <AlertTriangle className="h-4 w-4 shrink-0 text-[var(--warn-vivid)]" />
          ) : liveRun.phase === "error" ? (
            <ShieldAlert className="h-4 w-4 shrink-0 text-[var(--danger-vivid)]" />
          ) : (
            <CheckCircle2 className="h-4 w-4 shrink-0 text-[var(--chem-vivid)]" />
          )}
          <span className="truncate text-[12.5px] font-semibold text-[var(--text-primary)]">
            {phaseLabel}
          </span>
          {liveRun.branchOrder.length > 1 && (
            <span className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[var(--accent-soft)] px-2 py-0.5 text-[10px] font-medium text-[var(--accent)]">
              <GitBranch className="h-2.5 w-2.5" />
              {liveRun.branchOrder.length} 路并行
            </span>
          )}
        </div>
        {expanded ? (
          <ChevronDown className="h-4 w-4 shrink-0 text-[var(--text-muted)]" />
        ) : (
          <ChevronRight className="h-4 w-4 shrink-0 text-[var(--text-muted)]" />
        )}
      </button>

      {expanded && (
        <div className="space-y-2.5 border-t border-[var(--border-default)] px-4 py-3">
          {liveRun.plan?.recalled_template && (
            <div className="flex flex-wrap items-center gap-1.5 rounded-xl border border-[var(--chem-vivid)]/25 bg-[var(--chem-soft)] px-3 py-2 text-[11px] text-[var(--chem)]">
              <BookmarkCheck className="h-3.5 w-3.5 shrink-0" />
              <span className="tabular-nums">
                已召回靶点记忆模板{" "}
                <strong className="font-mono">
                  {liveRun.plan.recalled_template.target}
                </strong>
                （MW ≤ {liveRun.plan.recalled_template.thresholds.max_mw} Da,
                LogP ≤ {liveRun.plan.recalled_template.thresholds.max_logp}）
              </span>
            </div>
          )}

          {liveRun.branchOrder.length > 0 && (
            <div className="grid grid-cols-1 gap-2">
              {liveRun.branchOrder.map((id) => (
                <BranchCard
                  key={id}
                  threadId={threadId}
                  branch={liveRun.branches[id]}
                />
              ))}
            </div>
          )}

          {liveRun.standaloneTools.length > 0 && (
            <div className="space-y-1.5">
              {liveRun.standaloneTools.map((tool) => (
                <ToolRow
                  key={tool.toolCallId}
                  threadId={threadId}
                  tool={tool}
                />
              ))}
            </div>
          )}

          {liveRun.critiques.map((critic, idx) => (
            <div
              key={`${critic.node}-${critic.critique_passes}-${idx}`}
              className={cn(
                "rounded-xl border px-3 py-2 text-xs",
                critic.passed
                  ? "border-[var(--chem-vivid)]/25 bg-[var(--chem-soft)] text-[var(--chem)]"
                  : "border-[var(--warn-vivid)]/35 bg-[var(--warn-soft)] text-[var(--warn)]",
              )}
            >
              <div className="flex items-center gap-1.5 font-medium">
                {critic.passed ? (
                  <ShieldCheck className="h-3.5 w-3.5 shrink-0" />
                ) : (
                  <ShieldAlert className="h-3.5 w-3.5 shrink-0" />
                )}
                <span>
                  {critic.node === "ReviewAEEvidence"
                    ? "临床不良事件口径与冲突核查"
                    : "引用与结果完整性核查"}
                  （第 {critic.critique_passes} 轮）·{" "}
                  {critic.passed
                    ? "核查通过"
                    : critic.will_retry
                      ? "发现缺口，触发自动补检"
                      : "达到回环上限，进入汇总"}
                </span>
              </div>
              {critic.issues.length > 0 && (
                <ul className="mt-1.5 list-disc space-y-0.5 pl-5 text-[11px] text-[var(--text-secondary)]">
                  {critic.issues.map((issue, i) => (
                    <li key={`${issue.subtask_id}-${i}`}>{issue.detail}</li>
                  ))}
                </ul>
              )}
            </div>
          ))}

          {liveRun.phase === "awaiting_approval" && (
            <div className="flex items-center justify-between gap-2 rounded-xl border border-[var(--warn-vivid)]/35 bg-[var(--warn-soft)] px-3 py-2 text-xs text-[var(--text-primary)]">
              <span>
                工作流已在 <code>approve_analogs</code> 节点挂起，等待确认或编辑类似物 SMILES。
              </span>
              {onOpenApproval && (
                <button
                  type="button"
                  onClick={onOpenApproval}
                  className="shrink-0 rounded-full bg-[var(--warn-vivid)] px-3 py-1 text-[11px] font-semibold text-white transition hover:opacity-95 active:scale-95"
                >
                  前往审批台
                </button>
              )}
            </div>
          )}

          {liveRun.errorDetail !== null && (
            <div className="rounded-xl border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] px-3 py-2 text-xs text-[var(--danger)]">
              {liveRun.errorDetail}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
