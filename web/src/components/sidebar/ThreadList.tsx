import {
  Check,
  Database,
  MessageSquare,
  Pencil,
  Search,
  Trash2,
  X,
} from "lucide-react";
import { useState } from "react";

import { cn } from "../../lib/cn.ts";
import { formatRelativeTime } from "../../lib/time.ts";
import type { ThreadSummary } from "../../types/api.ts";

interface ThreadListProps {
  threads: ThreadSummary[];
  activeThreadId: string | null;
  loading: boolean;
  error: string | null;
  onSelect: (threadId: string) => void;
  onRename: (threadId: string, title: string) => Promise<void>;
  onDelete: (threadId: string) => Promise<void>;
}

export function ThreadList({
  threads,
  activeThreadId,
  loading,
  error,
  onSelect,
  onRename,
  onDelete,
}: ThreadListProps) {
  const [query, setQuery] = useState("");
  const [editingId, setEditingId] = useState<string | null>(null);
  const [draftTitle, setDraftTitle] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState<string | null>(null);

  const filtered = query.trim()
    ? threads.filter((item) =>
        item.title.toLowerCase().includes(query.trim().toLowerCase()),
      )
    : threads;

  const commitRename = async (threadId: string) => {
    const trimmed = draftTitle.trim();
    if (!trimmed) {
      setEditingId(null);
      return;
    }
    await onRename(threadId, trimmed);
    setEditingId(null);
  };

  return (
    <div className="flex h-full flex-col">
      <div className="px-3 pb-2 pt-1">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-2 h-3.5 w-3.5 text-[var(--text-muted)]" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="搜索会话..."
            className="h-7.5 w-full rounded-lg border border-transparent bg-[var(--bg-subtle)] pl-8 pr-7 text-xs text-[var(--text-primary)] outline-none transition placeholder:text-[var(--text-muted)] focus:border-[var(--accent)] focus:bg-[var(--bg-surface)] focus:ring-3 focus:ring-[var(--accent)]/15"
          />
          {query.length > 0 && (
            <button
              type="button"
              onClick={() => setQuery("")}
              title="清除搜索"
              className="absolute right-2 top-1.5 inline-flex h-4.5 w-4.5 items-center justify-center rounded-full bg-[var(--text-muted)]/25 text-[var(--text-secondary)] hover:text-[var(--text-primary)]"
            >
              <X className="h-2.5 w-2.5" />
            </button>
          )}
        </div>
      </div>

      {error !== null && (
        <div className="mx-3 mb-2 rounded-xl border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] px-2.5 py-2 text-xs text-[var(--danger)]">
          {error}
        </div>
      )}

      <div className="flex-1 space-y-1 overflow-y-auto px-2.5 pb-3">
        {loading && threads.length === 0 ? (
          <div className="px-3 py-10 text-center text-xs text-[var(--text-muted)]">
            正在加载会话列表...
          </div>
        ) : filtered.length === 0 ? (
          <div className="px-3 py-10 text-center text-xs text-[var(--text-muted)]">
            {query.trim() ? "没有匹配的会话" : "暂无历史会话，点击上方新建"}
          </div>
        ) : (
          filtered.map((item) => {
            const active = item.thread_id === activeThreadId;
            const isEditing = editingId === item.thread_id;
            const isDeleting = confirmDeleteId === item.thread_id;

            return (
              <div
                key={item.thread_id}
                onClick={() => {
                  if (!isEditing) {
                    onSelect(item.thread_id);
                  }
                }}
                className={cn(
                  "group relative cursor-pointer rounded-xl px-2.5 py-2 transition-all",
                  active
                    ? "apple-card ring-1 ring-[var(--accent)]/25"
                    : "hover:bg-[var(--bg-subtle)]",
                )}
              >
                {isEditing ? (
                  <div
                    className="flex items-center gap-1"
                    onClick={(e) => e.stopPropagation()}
                  >
                    <input
                      type="text"
                      value={draftTitle}
                      onChange={(e) => setDraftTitle(e.target.value)}
                      onKeyDown={(e) => {
                        if (e.key === "Enter") {
                          void commitRename(item.thread_id);
                        } else if (e.key === "Escape") {
                          setEditingId(null);
                        }
                      }}
                      autoFocus
                      className="h-6.5 flex-1 rounded-md border border-[var(--accent)] bg-[var(--bg-surface)] px-2 text-xs text-[var(--text-primary)] outline-none ring-2 ring-[var(--accent)]/15"
                    />
                    <button
                      type="button"
                      onClick={() => void commitRename(item.thread_id)}
                      className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-[var(--accent)] text-white"
                    >
                      <Check className="h-3 w-3" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setEditingId(null)}
                      className="inline-flex h-6 w-6 items-center justify-center rounded-md bg-[var(--bg-subtle)] text-[var(--text-muted)]"
                    >
                      <X className="h-3 w-3" />
                    </button>
                  </div>
                ) : (
                  <>
                    <div className="flex items-start justify-between gap-1.5">
                      <div className="flex min-w-0 items-center gap-2">
                        <MessageSquare
                          className={cn(
                            "h-3.5 w-3.5 shrink-0 transition-colors",
                            active
                              ? "text-[var(--accent)]"
                              : "text-[var(--text-muted)]",
                          )}
                        />
                        <span
                          className={cn(
                            "truncate text-[12.5px] leading-snug",
                            active
                              ? "font-semibold text-[var(--text-primary)]"
                              : "font-medium text-[var(--text-primary)]",
                          )}
                        >
                          {item.title}
                        </span>
                      </div>

                      <div
                        className={cn(
                          "flex shrink-0 items-center gap-0.5",
                          isDeleting
                            ? "opacity-100"
                            : "opacity-0 transition group-hover:opacity-100",
                        )}
                        onClick={(e) => e.stopPropagation()}
                      >
                        {isDeleting ? (
                          <>
                            <button
                              type="button"
                              onClick={() => {
                                setConfirmDeleteId(null);
                                void onDelete(item.thread_id);
                              }}
                              className="rounded-md bg-[var(--danger-vivid)] px-1.5 py-0.5 text-[10px] font-medium text-white transition hover:opacity-90"
                            >
                              确认删
                            </button>
                            <button
                              type="button"
                              onClick={() => setConfirmDeleteId(null)}
                              className="rounded-md px-1 py-0.5 text-[10px] text-[var(--text-muted)] hover:bg-[var(--bg-subtle)]"
                            >
                              取消
                            </button>
                          </>
                        ) : (
                          <>
                            <button
                              type="button"
                              title="重命名"
                              onClick={() => {
                                setEditingId(item.thread_id);
                                setDraftTitle(item.title);
                                setConfirmDeleteId(null);
                              }}
                              className="inline-flex h-5.5 w-5.5 items-center justify-center rounded-md text-[var(--text-muted)] transition hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]"
                            >
                              <Pencil className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              title={
                                item.status === "running"
                                  ? "运行中的会话不可删除"
                                  : "删除会话"
                              }
                              disabled={item.status === "running"}
                              onClick={() => setConfirmDeleteId(item.thread_id)}
                              className="inline-flex h-5.5 w-5.5 items-center justify-center rounded-md text-[var(--text-muted)] transition hover:bg-[var(--danger-soft)] hover:text-[var(--danger)] disabled:cursor-not-allowed disabled:opacity-35"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </>
                        )}
                      </div>
                    </div>

                    <div className="mt-1.5 flex items-center justify-between gap-2 pl-5.5 text-[11px] text-[var(--text-muted)]">
                      <div className="flex min-w-0 items-center gap-1.5">
                        {item.status === "awaiting_approval" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--warn-soft)] px-1.5 py-0.25 text-[10px] font-medium text-[var(--warn)]">
                            <span className="h-1.5 w-1.5 rounded-full bg-[var(--warn-vivid)]" />
                            待审批
                          </span>
                        )}
                        {item.status === "running" && (
                          <span className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-soft)] px-1.5 py-0.25 text-[10px] font-medium text-[var(--accent)]">
                            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-[var(--accent)]" />
                            运行中
                          </span>
                        )}
                        {item.status === "error" && (
                          <span className="rounded-full bg-[var(--danger-soft)] px-1.5 py-0.25 text-[10px] font-medium text-[var(--danger)]">
                            异常
                          </span>
                        )}
                        {item.dataset_id !== null && (
                          <span className="inline-flex max-w-24 items-center gap-0.5 truncate rounded-md bg-[var(--bg-subtle)] px-1.5 py-0.25 font-mono text-[10px] text-[var(--text-secondary)]">
                            <Database className="h-2.5 w-2.5 shrink-0" />
                            <span className="truncate">{item.dataset_id}</span>
                          </span>
                        )}
                      </div>
                      <span className="tabular-nums shrink-0 text-[10.5px]">
                        {formatRelativeTime(item.updated_at)}
                      </span>
                    </div>
                  </>
                )}
              </div>
            );
          })
        )}
      </div>
    </div>
  );
}
