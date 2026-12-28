import {
  Check,
  Download,
  FlaskConical,
  Moon,
  PanelLeft,
  PanelRight,
  Pencil,
  Sun,
  User,
  X,
} from "lucide-react";
import { useEffect, useState } from "react";

import type { Theme } from "../../hooks/useTheme.ts";
import { cn } from "../../lib/cn.ts";
import type { ThreadStatus } from "../../types/api.ts";

interface TopBarProps {
  threadTitle: string | null;
  threadStatus: ThreadStatus | null;
  canRename: boolean;
  onRename: (nextTitle: string) => Promise<void>;
  userId: string;
  onChangeUserId: (nextUserId: string) => void;
  apiHealthy: boolean | null;
  theme: Theme;
  onToggleTheme: () => void;
  leftOpen: boolean;
  onToggleLeft: () => void;
  rightOpen: boolean;
  onToggleRight: () => void;
  canExport: boolean;
  onExportReport: () => void;
  pendingApprovalCount: number;
}

const STATUS_BADGE: Record<
  ThreadStatus,
  { label: string; dot: string; pill: string }
> = {
  idle: {
    label: "就绪",
    dot: "bg-emerald-500",
    pill: "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300",
  },
  running: {
    label: "运行中",
    dot: "bg-indigo-500 animate-pulse",
    pill: "bg-indigo-500/12 text-indigo-700 dark:text-indigo-300",
  },
  awaiting_approval: {
    label: "待分子审批",
    dot: "bg-amber-500 animate-pulse",
    pill: "bg-amber-500/15 text-amber-700 dark:text-amber-300",
  },
  error: {
    label: "上次异常",
    dot: "bg-rose-500",
    pill: "bg-rose-500/12 text-rose-700 dark:text-rose-300",
  },
};

export function TopBar({
  threadTitle,
  threadStatus,
  canRename,
  onRename,
  userId,
  onChangeUserId,
  apiHealthy,
  theme,
  onToggleTheme,
  leftOpen,
  onToggleLeft,
  rightOpen,
  onToggleRight,
  canExport,
  onExportReport,
  pendingApprovalCount,
}: TopBarProps) {
  const [editingTitle, setEditingTitle] = useState(false);
  const [draftTitle, setDraftTitle] = useState(threadTitle ?? "");
  const [editingUser, setEditingUser] = useState(false);
  const [draftUser, setDraftUser] = useState(userId);
  const [userError, setUserError] = useState<string | null>(null);

  useEffect(() => {
    setDraftTitle(threadTitle ?? "");
    setEditingTitle(false);
  }, [threadTitle]);

  useEffect(() => {
    setDraftUser(userId);
  }, [userId]);

  const commitTitle = async () => {
    const trimmed = draftTitle.trim();
    if (!trimmed || trimmed === threadTitle) {
      setEditingTitle(false);
      setDraftTitle(threadTitle ?? "");
      return;
    }
    await onRename(trimmed);
    setEditingTitle(false);
  };

  const commitUser = () => {
    const trimmed = draftUser.trim();
    if (
      !trimmed ||
      /\s/.test(trimmed) ||
      trimmed.includes(".") ||
      trimmed === "langgraph"
    ) {
      setUserError("不可含空白、句点或保留名 langgraph");
      return;
    }
    setUserError(null);
    onChangeUserId(trimmed);
    setEditingUser(false);
  };

  const badge = threadStatus === null ? null : STATUS_BADGE[threadStatus];

  return (
    <header className="flex h-12 shrink-0 items-center justify-between border-b border-[var(--border-default)] bg-[var(--bg-surface)] px-3">
      <div className="flex min-w-0 items-center gap-2">
        <button
          type="button"
          onClick={onToggleLeft}
          title={leftOpen ? "折叠左栏" : "展开左栏"}
          className={cn(
            "inline-flex h-8 w-8 items-center justify-center rounded-md border border-transparent text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]",
            leftOpen && "bg-[var(--bg-subtle)] text-[var(--text-primary)]",
          )}
        >
          <PanelLeft className="h-4 w-4" />
        </button>

        <div className="flex items-center gap-2 pr-2">
          <div className="flex h-7 w-7 items-center justify-center rounded-lg bg-indigo-600 text-white shadow-xs">
            <FlaskConical className="h-4 w-4" />
          </div>
          <div className="flex items-baseline gap-2">
            <span className="text-sm font-semibold tracking-tight text-[var(--text-primary)]">
              PharmaFlow
            </span>
            <span className="hidden rounded-full border border-indigo-500/20 bg-indigo-500/10 px-2 py-0.5 text-[11px] font-medium text-indigo-700 sm:inline-block dark:text-indigo-300">
              KRAS G12C Workbench
            </span>
          </div>
        </div>
      </div>

      <div className="flex min-w-0 max-w-md flex-1 items-center justify-center gap-2 px-3">
        {threadTitle !== null &&
          (editingTitle ? (
            <div className="flex w-full max-w-xs items-center gap-1">
              <input
                type="text"
                value={draftTitle}
                onChange={(e) => setDraftTitle(e.target.value)}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    void commitTitle();
                  } else if (e.key === "Escape") {
                    setEditingTitle(false);
                    setDraftTitle(threadTitle);
                  }
                }}
                autoFocus
                maxLength={120}
                className="h-7 flex-1 rounded-md border border-[var(--accent)] bg-[var(--bg-surface)] px-2 text-xs text-[var(--text-primary)] outline-none"
              />
              <button
                type="button"
                onClick={() => void commitTitle()}
                className="inline-flex h-7 w-7 items-center justify-center rounded-md bg-[var(--accent)] text-white hover:bg-[var(--accent-hover)]"
              >
                <Check className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => {
                  setEditingTitle(false);
                  setDraftTitle(threadTitle);
                }}
                className="inline-flex h-7 w-7 items-center justify-center rounded-md border border-[var(--border-default)] text-[var(--text-secondary)] hover:bg-[var(--bg-subtle)]"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : (
            <div className="flex min-w-0 items-center gap-1.5">
              <span className="truncate text-xs font-medium text-[var(--text-primary)]">
                {threadTitle}
              </span>
              {canRename && (
                <button
                  type="button"
                  onClick={() => setEditingTitle(true)}
                  title="重命名会话"
                  className="inline-flex h-6 w-6 shrink-0 items-center justify-center rounded text-[var(--text-muted)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                >
                  <Pencil className="h-3 w-3" />
                </button>
              )}
            </div>
          ))}

        {badge !== null && (
          <span
            className={cn(
              "inline-flex shrink-0 items-center gap-1.5 rounded-full px-2 py-0.5 text-[11px] font-medium",
              badge.pill,
            )}
          >
            <span className={cn("h-1.5 w-1.5 rounded-full", badge.dot)} />
            {badge.label}
          </span>
        )}
      </div>

      <div className="flex items-center gap-2">
        <div
          title={
            apiHealthy === null
              ? "正在检测后端状态"
              : apiHealthy
                ? "FastAPI 后端在线"
                : "FastAPI 后端不可用"
          }
          className="hidden items-center gap-1.5 rounded-full border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2.5 py-1 text-[11px] text-[var(--text-secondary)] md:flex"
        >
          <span
            className={cn(
              "h-2 w-2 rounded-full",
              apiHealthy === null
                ? "bg-slate-400"
                : apiHealthy
                  ? "bg-emerald-500"
                  : "bg-rose-500",
            )}
          />
          <span>
            {apiHealthy === null
              ? "检测中"
              : apiHealthy
                ? "API 正常"
                : "API 离线"}
          </span>
        </div>

        <div className="relative">
          <button
            type="button"
            onClick={() => {
              setEditingUser((v) => !v);
              setUserError(null);
            }}
            className="inline-flex h-8 items-center gap-1.5 rounded-md border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-secondary)] transition hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
          >
            <User className="h-3.5 w-3.5 text-[var(--accent)]" />
            <span className="max-w-24 truncate font-mono text-[11px]">
              {userId}
            </span>
          </button>

          {editingUser && (
            <div className="absolute right-0 top-10 z-50 w-64 rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-3 shadow-lg">
              <div className="mb-1.5 text-xs font-medium text-[var(--text-primary)]">
                切换用户空间（隔离会话与记忆模板）
              </div>
              <div className="flex gap-1.5">
                <input
                  type="text"
                  value={draftUser}
                  onChange={(e) => setDraftUser(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      commitUser();
                    }
                  }}
                  placeholder="例如 researcher_a"
                  className="h-8 flex-1 rounded-md border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                />
                <button
                  type="button"
                  onClick={commitUser}
                  className="h-8 rounded-md bg-[var(--accent)] px-2.5 text-xs font-medium text-white hover:bg-[var(--accent-hover)]"
                >
                  切换
                </button>
              </div>
              {userError !== null && (
                <p className="mt-1.5 text-[11px] text-rose-600 dark:text-rose-400">
                  {userError}
                </p>
              )}
            </div>
          )}
        </div>

        {canExport && (
          <button
            type="button"
            onClick={onExportReport}
            title="导出当前会话为 Markdown 研判报告"
            className="inline-flex h-8 items-center gap-1 rounded-md border border-[var(--border-default)] bg-[var(--bg-canvas)] px-2.5 text-xs font-medium text-[var(--text-secondary)] transition hover:border-[var(--accent)] hover:text-[var(--accent)]"
          >
            <Download className="h-3.5 w-3.5" />
            <span className="hidden lg:inline">导出报告</span>
          </button>
        )}

        <button
          type="button"
          onClick={onToggleTheme}
          title={theme === "light" ? "切换深色模式" : "切换浅色模式"}
          className="inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
        >
          {theme === "light" ? (
            <Moon className="h-4 w-4" />
          ) : (
            <Sun className="h-4 w-4" />
          )}
        </button>

        <button
          type="button"
          onClick={onToggleRight}
          title={rightOpen ? "折叠科研工作台" : "展开科研工作台"}
          className={cn(
            "relative inline-flex h-8 w-8 items-center justify-center rounded-md text-[var(--text-secondary)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]",
            rightOpen && "bg-[var(--bg-subtle)] text-[var(--text-primary)]",
          )}
        >
          <PanelRight className="h-4 w-4" />
          {pendingApprovalCount > 0 && !rightOpen && (
            <span className="absolute right-1 top-1 h-2 w-2 rounded-full bg-amber-500 ring-2 ring-[var(--bg-surface)]" />
          )}
        </button>
      </div>
    </header>
  );
}
