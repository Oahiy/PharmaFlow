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
import { useEffect, useRef, useState } from "react";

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
    dot: "bg-[var(--chem-vivid)]",
    pill: "bg-[var(--chem-soft)] text-[var(--chem)]",
  },
  running: {
    label: "运行中",
    dot: "bg-[var(--accent)] animate-pulse",
    pill: "bg-[var(--accent-soft)] text-[var(--accent)]",
  },
  awaiting_approval: {
    label: "待分子审批",
    dot: "bg-[var(--warn-vivid)] animate-pulse",
    pill: "bg-[var(--warn-soft)] text-[var(--warn)]",
  },
  error: {
    label: "上次异常",
    dot: "bg-[var(--danger-vivid)]",
    pill: "bg-[var(--danger-soft)] text-[var(--danger)]",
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
  const userPopoverRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    setDraftTitle(threadTitle ?? "");
    setEditingTitle(false);
  }, [threadTitle]);

  useEffect(() => {
    setDraftUser(userId);
  }, [userId]);

  useEffect(() => {
    if (!editingUser) {
      return;
    }
    const handlePointerDown = (e: MouseEvent) => {
      if (
        userPopoverRef.current &&
        !userPopoverRef.current.contains(e.target as Node)
      ) {
        setEditingUser(false);
        setUserError(null);
      }
    };
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        setEditingUser(false);
        setUserError(null);
      }
    };
    window.addEventListener("mousedown", handlePointerDown);
    window.addEventListener("keydown", handleKeyDown);
    return () => {
      window.removeEventListener("mousedown", handlePointerDown);
      window.removeEventListener("keydown", handleKeyDown);
    };
  }, [editingUser]);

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
    <header className="apple-glass relative z-30 flex h-13 shrink-0 items-center justify-between border-b border-[var(--border-default)] px-3.5 select-none">
      {/* Left: Sidebar toggle & Brand */}
      <div className="flex min-w-0 items-center gap-2.5">
        <button
          type="button"
          onClick={onToggleLeft}
          title={leftOpen ? "折叠导航栏 (⌘/Ctrl+B)" : "展开导航栏 (⌘/Ctrl+B)"}
          className={cn(
            "inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-secondary)] transition active:scale-95 hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]",
            leftOpen && "bg-[var(--bg-subtle)] text-[var(--text-primary)]",
          )}
        >
          <PanelLeft className="h-4 w-4" />
        </button>

        <div className="flex items-center gap-2.5 pr-1">
          <div className="flex h-7.5 w-7.5 items-center justify-center rounded-[9px] bg-gradient-to-b from-[#198BFF] to-[#0071E3] text-white shadow-[0_1px_3px_rgba(0,113,227,0.35),inset_0_1px_0_rgba(255,255,255,0.28)]">
            <FlaskConical className="h-4 w-4 stroke-[2.1]" />
          </div>
          <div className="flex items-center gap-2">
            <span className="text-[14px] font-semibold tracking-[-0.02em] text-[var(--text-primary)]">
              PharmaFlow
            </span>
            <span className="hidden rounded-full bg-[var(--bg-subtle)] px-2 py-0.5 text-[10.5px] font-medium tracking-tight text-[var(--text-secondary)] sm:inline-block">
              KRAS G12C
            </span>
          </div>
        </div>
      </div>

      {/* Center: Session document title & status pill */}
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
                className="h-7 flex-1 rounded-lg border border-[var(--accent)] bg-[var(--bg-surface)] px-2.5 text-xs text-[var(--text-primary)] outline-none ring-3 ring-[var(--accent)]/15"
              />
              <button
                type="button"
                onClick={() => void commitTitle()}
                className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--accent)] text-white transition hover:bg-[var(--accent-hover)] active:scale-95"
              >
                <Check className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => {
                  setEditingTitle(false);
                  setDraftTitle(threadTitle);
                }}
                className="inline-flex h-7 w-7 items-center justify-center rounded-lg bg-[var(--bg-subtle)] text-[var(--text-secondary)] transition hover:text-[var(--text-primary)] active:scale-95"
              >
                <X className="h-3.5 w-3.5" />
              </button>
            </div>
          ) : (
            <div
              onDoubleClick={() => {
                if (canRename) {
                  setEditingTitle(true);
                }
              }}
              className="group flex min-w-0 items-center gap-1 rounded-lg px-2 py-1 transition hover:bg-[var(--bg-subtle)]/70"
            >
              <span className="truncate text-[13px] font-medium tracking-[-0.01em] text-[var(--text-primary)]">
                {threadTitle}
              </span>
              {canRename && (
                <button
                  type="button"
                  onClick={() => setEditingTitle(true)}
                  title="重命名会话（或双击标题）"
                  className="inline-flex h-5.5 w-5.5 shrink-0 items-center justify-center rounded-md text-[var(--text-muted)] opacity-70 transition group-hover:opacity-100 hover:text-[var(--text-primary)]"
                >
                  <Pencil className="h-3 w-3" />
                </button>
              )}
            </div>
          ))}

        {badge !== null && (
          <span
            className={cn(
              "inline-flex shrink-0 items-center gap-1.5 rounded-full px-2.5 py-0.5 text-[11px] font-medium",
              badge.pill,
            )}
          >
            <span className={cn("h-1.5 w-1.5 rounded-full", badge.dot)} />
            {badge.label}
          </span>
        )}
      </div>

      {/* Right: Health, Workspace User, Export, Theme, Inspector toggle */}
      <div className="flex items-center gap-1.5">
        <div
          title={
            apiHealthy === null
              ? "正在检测后端状态"
              : apiHealthy
                ? "FastAPI 后端在线"
                : "FastAPI 后端不可用"
          }
          className="hidden items-center gap-1.5 rounded-full bg-[var(--bg-subtle)] px-2.5 py-1 text-[11px] font-medium text-[var(--text-secondary)] md:flex"
        >
          <span
            className={cn(
              "h-1.5 w-1.5 rounded-full",
              apiHealthy === null
                ? "bg-[var(--text-muted)]"
                : apiHealthy
                  ? "bg-[var(--chem-vivid)]"
                  : "bg-[var(--danger-vivid)]",
            )}
          />
          <span>
            {apiHealthy === null
              ? "检测中"
              : apiHealthy
                ? "服务在线"
                : "服务离线"}
          </span>
        </div>

        <div ref={userPopoverRef} className="relative">
          <button
            type="button"
            onClick={() => {
              setEditingUser((v) => !v);
              setUserError(null);
            }}
            title="切换研究员用户空间"
            className={cn(
              "inline-flex h-8 items-center gap-1.5 rounded-full border border-[var(--border-default)] bg-[var(--bg-surface)]/80 px-2.5 text-xs text-[var(--text-secondary)] transition active:scale-[0.98] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]",
              editingUser &&
                "border-[var(--accent)] text-[var(--text-primary)] ring-3 ring-[var(--accent)]/15",
            )}
          >
            <User className="h-3.5 w-3.5 text-[var(--accent)]" />
            <span className="max-w-24 truncate font-mono text-[11px]">
              {userId}
            </span>
          </button>

          {editingUser && (
            <div className="apple-sheet-animate absolute right-0 top-10.5 z-50 w-68 rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-surface)] p-3.5 shadow-[var(--shadow-floating)]">
              <div className="mb-1 text-xs font-semibold text-[var(--text-primary)]">
                研究员工作空间
              </div>
              <p className="mb-2.5 text-[11px] leading-relaxed text-[var(--text-muted)]">
                不同用户 ID 的历史会话与靶点记忆模板彼此独立隔离。
              </p>
              <div className="flex gap-1.5">
                <input
                  type="text"
                  value={draftUser}
                  autoFocus
                  onChange={(e) => setDraftUser(e.target.value)}
                  onKeyDown={(e) => {
                    if (e.key === "Enter") {
                      commitUser();
                    }
                  }}
                  placeholder="例如 researcher_a"
                  className="h-8 flex-1 rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)] focus:ring-3 focus:ring-[var(--accent)]/15"
                />
                <button
                  type="button"
                  onClick={commitUser}
                  className="h-8 rounded-lg bg-[var(--accent)] px-3 text-xs font-medium text-white transition hover:bg-[var(--accent-hover)] active:scale-95"
                >
                  切换
                </button>
              </div>
              {userError !== null && (
                <p className="mt-2 text-[11px] text-[var(--danger)]">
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
            className="inline-flex h-8 items-center gap-1.5 rounded-full border border-[var(--border-default)] bg-[var(--bg-surface)]/80 px-3 text-xs font-medium text-[var(--text-secondary)] transition active:scale-[0.98] hover:border-[var(--border-strong)] hover:text-[var(--text-primary)]"
          >
            <Download className="h-3.5 w-3.5 text-[var(--accent)]" />
            <span className="hidden lg:inline">导出报告</span>
          </button>
        )}

        <button
          type="button"
          onClick={onToggleTheme}
          title={theme === "light" ? "切换深色外观" : "切换浅色外观"}
          className="inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-secondary)] transition active:scale-95 hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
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
          title={
            rightOpen
              ? "折叠科研检查器 (⌘/Ctrl+I)"
              : "展开科研检查器 (⌘/Ctrl+I)"
          }
          className={cn(
            "relative inline-flex h-8 w-8 items-center justify-center rounded-lg text-[var(--text-secondary)] transition active:scale-95 hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]",
            rightOpen && "bg-[var(--bg-subtle)] text-[var(--text-primary)]",
          )}
        >
          <PanelRight className="h-4 w-4" />
          {pendingApprovalCount > 0 && !rightOpen && (
            <span className="absolute right-1.5 top-1.5 h-2 w-2 rounded-full bg-[var(--warn-vivid)] ring-2 ring-[var(--bg-surface)]" />
          )}
        </button>
      </div>
    </header>
  );
}
