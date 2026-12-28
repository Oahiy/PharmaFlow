import {
  AlertTriangle,
  Bot,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Code2,
  Database,
  FileSearch,
  User,
  Wrench,
} from "lucide-react";
import { Children, cloneElement, isValidElement, useState, type ReactNode } from "react";
import ReactMarkdown, { type Components } from "react-markdown";
import remarkGfm from "remark-gfm";

import { api } from "../../lib/api.ts";
import {
  extractAttachedDataset,
  splitCitationSegments,
} from "../../lib/citations.ts";
import { cn } from "../../lib/cn.ts";
import type {
  AIHistoryMessage,
  ArtifactReference,
  ToolHistoryMessage,
} from "../../types/api.ts";

export function contentToText(
  content: string | Array<string | Record<string, unknown>>,
): string {
  if (typeof content === "string") {
    return content;
  }
  return content
    .map((block) => {
      if (typeof block === "string") {
        return block;
      }
      if (typeof block.text === "string") {
        return block.text;
      }
      return "";
    })
    .join("");
}

function decorateCitations(
  children: ReactNode,
  onSelectCitation: (citationId: string) => void,
): ReactNode {
  return Children.map(children, (child, index) => {
    if (typeof child === "string") {
      const segments = splitCitationSegments(child);
      if (segments.length === 1 && segments[0].type === "text") {
        return child;
      }
      return (
        <span key={index}>
          {segments.map((seg, i) =>
            seg.type === "text" ? (
              seg.value
            ) : (
              <button
                key={`${seg.citation.canonicalId}-${i}`}
                type="button"
                onClick={() => onSelectCitation(seg.citation.canonicalId)}
                title={`在右侧工作台查看出处 ${seg.citation.canonicalId}`}
                className="mx-0.5 inline-flex items-center gap-0.5 rounded-md border border-indigo-500/30 bg-[var(--accent-soft)] px-1.5 py-0.25 font-mono text-[11px] font-medium text-[var(--accent)] transition hover:bg-indigo-600 hover:text-white"
              >
                <FileSearch className="h-2.5 w-2.5" />
                {seg.citation.raw}
              </button>
            ),
          )}
        </span>
      );
    }
    if (isValidElement<{ children?: ReactNode }>(child) && child.props.children) {
      if (child.type === "code" || child.type === "pre") {
        return child;
      }
      return cloneElement(child, {
        children: decorateCitations(child.props.children, onSelectCitation),
      });
    }
    return child;
  });
}

export function MarkdownReply({
  text,
  onSelectCitation,
}: {
  text: string;
  onSelectCitation: (citationId: string) => void;
}) {
  const components: Components = {
    p: ({ children }) => <p>{decorateCitations(children, onSelectCitation)}</p>,
    li: ({ children }) => (
      <li>{decorateCitations(children, onSelectCitation)}</li>
    ),
    td: ({ children }) => (
      <td>{decorateCitations(children, onSelectCitation)}</td>
    ),
    th: ({ children }) => (
      <th>{decorateCitations(children, onSelectCitation)}</th>
    ),
    blockquote: ({ children }) => (
      <blockquote>{decorateCitations(children, onSelectCitation)}</blockquote>
    ),
  };

  return (
    <div className="pf-prose">
      <ReactMarkdown remarkPlugins={[remarkGfm]} components={components}>
        {text}
      </ReactMarkdown>
    </div>
  );
}

export function UserMessageBubble({ content }: { content: string }) {
  const { prompt, datasetId } = extractAttachedDataset(content);
  return (
    <div className="flex justify-end">
      <div className="max-w-[85%] rounded-2xl rounded-tr-sm bg-indigo-600 px-4 py-2.5 text-sm leading-relaxed text-white shadow-xs">
        <div className="flex items-start gap-2">
          <div className="whitespace-pre-wrap break-words">{prompt}</div>
          <User className="mt-0.5 h-4 w-4 shrink-0 opacity-75" />
        </div>
        {datasetId !== null && (
          <div className="mt-2 inline-flex items-center gap-1 rounded-md bg-white/15 px-2 py-0.5 font-mono text-[11px]">
            <Database className="h-3 w-3" />
            <span>{datasetId}</span>
          </div>
        )}
      </div>
    </div>
  );
}

export function AssistantMessageBubble({
  text,
  streaming = false,
  onSelectCitation,
}: {
  text: string;
  streaming?: boolean;
  onSelectCitation: (citationId: string) => void;
}) {
  return (
    <div className="flex items-start gap-2.5">
      <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--accent)] shadow-2xs">
        <Bot className="h-4 w-4" />
      </div>
      <div className="min-w-0 flex-1 rounded-2xl rounded-tl-sm border border-[var(--border-default)] bg-[var(--bg-surface)] px-4 py-3 shadow-2xs">
        <MarkdownReply text={text} onSelectCitation={onSelectCitation} />
        {streaming && (
          <span className="ml-1 inline-block h-3.5 w-1.5 animate-pulse rounded-xs bg-[var(--accent)] align-middle" />
        )}
      </div>
    </div>
  );
}

export interface HistoryToolExchange {
  calls: AIHistoryMessage["tool_calls"];
  results: ToolHistoryMessage[];
}

export function HistoryToolGroup({
  threadId,
  exchange,
}: {
  threadId: string;
  exchange: HistoryToolExchange;
}) {
  const [open, setOpen] = useState(false);
  const charts: ArtifactReference[] = exchange.results.flatMap(
    (item) => item.files ?? [],
  );
  const hasErrors = exchange.results.some((item) => item.status === "error");

  return (
    <div className="space-y-2 pl-9">
      <div className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)]">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-[var(--bg-subtle)]/70"
        >
          <div className="flex min-w-0 items-center gap-2">
            {hasErrors ? (
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-amber-500" />
            ) : (
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-emerald-500" />
            )}
            <Wrench className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
            <span className="truncate font-medium text-[var(--text-secondary)]">
              已调用 {exchange.results.length || exchange.calls.length} 次工具（
              {Array.from(
                new Set([
                  ...exchange.calls.map((c) => c.name),
                  ...exchange.results
                    .map((r) => r.name)
                    .filter((n): n is string => n !== null),
                ]),
              ).join("、")}
              ）
            </span>
          </div>
          {open ? (
            <ChevronDown className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
          ) : (
            <ChevronRight className="h-3.5 w-3.5 shrink-0 text-[var(--text-muted)]" />
          )}
        </button>

        {open && (
          <div className="space-y-2 border-t border-[var(--border-default)] bg-[var(--bg-canvas)]/60 p-2.5 text-xs">
            {exchange.calls.map((call, idx) => {
              const req =
                call.name === "run_python" &&
                typeof call.args.request === "object" &&
                call.args.request !== null
                  ? (call.args.request as Record<string, unknown>)
                  : null;
              return (
                <div
                  key={call.id ?? `${call.name}-${idx}`}
                  className="rounded-lg border border-[var(--border-default)] bg-[var(--bg-surface)] p-2"
                >
                  <div className="mb-1 flex items-center gap-1.5 font-mono text-[11px] font-semibold text-[var(--text-primary)]">
                    {req ? (
                      <Code2 className="h-3.5 w-3.5 text-indigo-500" />
                    ) : (
                      <Wrench className="h-3 w-3 text-[var(--text-muted)]" />
                    )}
                    <span>{call.name}</span>
                  </div>
                  {req && typeof req.code === "string" ? (
                    <pre className="max-h-48 overflow-auto rounded bg-[var(--bg-subtle)] p-2 font-mono text-[11px]">
                      {req.code}
                    </pre>
                  ) : (
                    <pre className="max-h-32 overflow-auto rounded bg-[var(--bg-subtle)] p-2 font-mono text-[11px] text-[var(--text-secondary)]">
                      {JSON.stringify(call.args, null, 2)}
                    </pre>
                  )}
                </div>
              );
            })}

            {exchange.results.map((result) => {
              const text = contentToText(result.content);
              return (
                <div
                  key={result.tool_call_id}
                  className={cn(
                    "rounded-lg border p-2",
                    result.status === "error"
                      ? "border-rose-500/30 bg-[var(--danger-soft)]"
                      : "border-[var(--border-default)] bg-[var(--bg-surface)]",
                  )}
                >
                  <div className="mb-1 flex items-center justify-between font-mono text-[11px]">
                    <span className="font-medium text-[var(--text-primary)]">
                      {result.name ?? "tool"}
                    </span>
                    <span
                      className={cn(
                        "rounded px-1.5 py-0.25 text-[10px]",
                        result.status === "error"
                          ? "bg-rose-500/15 text-rose-700 dark:text-rose-300"
                          : "bg-emerald-500/12 text-emerald-700 dark:text-emerald-300",
                      )}
                    >
                      {result.status}
                    </span>
                  </div>
                  <pre className="max-h-40 overflow-auto whitespace-pre-wrap break-all rounded bg-[var(--bg-subtle)] p-2 font-mono text-[11px] text-[var(--text-secondary)]">
                    {text.length > 600 ? `${text.slice(0, 600)}…` : text}
                  </pre>
                </div>
              );
            })}
          </div>
        )}
      </div>

      {charts.length > 0 && (
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          {charts.map((file) => (
            <figure
              key={file.artifact_id}
              className="overflow-hidden rounded-xl border border-[var(--border-default)] bg-white p-2 shadow-2xs"
            >
              <img
                src={api.artifactUrl(threadId, file.artifact_id)}
                alt={file.filename}
                className="max-h-64 w-full object-contain"
              />
              <figcaption className="mt-1.5 truncate px-1 text-[11px] font-medium text-slate-600">
                {file.filename}
              </figcaption>
            </figure>
          ))}
        </div>
      )}
    </div>
  );
}
