import {
  AlertTriangle,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronRight,
  Code2,
  Copy,
  Database,
  FileSearch,
  Sparkles,
  Wrench,
} from "lucide-react";
import {
  Children,
  cloneElement,
  isValidElement,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";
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
                title={`在右侧检查器查看原文溯源 ${seg.citation.canonicalId}`}
                className="mx-0.5 inline-flex items-center gap-0.5 rounded-full border border-[var(--accent)]/22 bg-[var(--accent-soft)] px-2 py-0.25 align-baseline font-mono text-[11px] font-medium text-[var(--accent)] transition hover:bg-[var(--accent)] hover:text-white active:scale-95"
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
      <div className="max-w-[84%] rounded-[20px] rounded-br-[6px] bg-[#0071E3] px-4 py-2.5 text-[14px] leading-relaxed text-white shadow-[0_2px_10px_-2px_rgba(0,113,227,0.28)] dark:bg-[#0A84FF]">
        <div className="whitespace-pre-wrap break-words">{prompt}</div>
        {datasetId !== null && (
          <div className="mt-2 inline-flex items-center gap-1 rounded-full bg-white/18 px-2.5 py-0.5 font-mono text-[11px] font-medium">
            <Database className="h-3 w-3" />
            <span>{datasetId}</span>
          </div>
        )}
      </div>
    </div>
  );
}

async function copyTextToClipboard(value: string): Promise<boolean> {
  if (typeof navigator !== "undefined" && navigator.clipboard?.writeText) {
    try {
      await navigator.clipboard.writeText(value);
      return true;
    } catch {
      // Fall through to legacy textarea copy when clipboard API is blocked on non-HTTPS origins.
    }
  }
  if (typeof document === "undefined") {
    return false;
  }
  const textarea = document.createElement("textarea");
  textarea.value = value;
  textarea.setAttribute("readonly", "");
  textarea.style.position = "fixed";
  textarea.style.opacity = "0";
  document.body.appendChild(textarea);
  textarea.select();
  const ok = document.execCommand("copy");
  document.body.removeChild(textarea);
  return ok;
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
  const [copied, setCopied] = useState(false);
  const timerRef = useRef<number | null>(null);

  useEffect(() => {
    return () => {
      if (timerRef.current !== null) {
        window.clearTimeout(timerRef.current);
      }
    };
  }, []);

  const handleCopy = async () => {
    if (!text.trim()) {
      return;
    }
    const ok = await copyTextToClipboard(text);
    if (!ok) {
      return;
    }
    setCopied(true);
    if (timerRef.current !== null) {
      window.clearTimeout(timerRef.current);
    }
    timerRef.current = window.setTimeout(() => {
      setCopied(false);
      timerRef.current = null;
    }, 1500);
  };

  return (
    <div className="flex items-start gap-3">
      <div className="mt-0.5 flex h-7.5 w-7.5 shrink-0 items-center justify-center rounded-[10px] border border-[var(--border-default)] bg-[var(--bg-surface)] text-[var(--accent)] shadow-2xs">
        <Sparkles className="h-3.5 w-3.5" />
      </div>
      <div className="min-w-0 flex-1">
        <div className="apple-card rounded-[20px] rounded-tl-[6px] px-4.5 py-3.5">
          <MarkdownReply text={text} onSelectCitation={onSelectCitation} />
          {streaming && (
            <span className="ml-1 inline-block h-3.5 w-1.5 animate-pulse rounded-full bg-[var(--accent)] align-middle" />
          )}
        </div>
        {!streaming && text.trim().length > 0 && (
          <div className="mt-1.5 flex items-center gap-1 pl-1">
            <button
              type="button"
              onClick={() => void handleCopy()}
              title={copied ? "已复制全文" : "复制回复全文 (Markdown)"}
              aria-label={copied ? "已复制全文" : "复制回复全文"}
              className={cn(
                "inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[11px] font-medium transition active:scale-95",
                copied
                  ? "bg-[var(--chem-soft)] text-[var(--chem)]"
                  : "text-[var(--text-muted)] hover:bg-[var(--bg-subtle)] hover:text-[var(--text-primary)]",
              )}
            >
              {copied ? (
                <>
                  <Check className="h-3 w-3 text-[var(--chem-vivid)]" />
                  <span>已复制</span>
                </>
              ) : (
                <>
                  <Copy className="h-3 w-3" />
                  <span>复制</span>
                </>
              )}
            </button>
          </div>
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
    <div className="space-y-2.5 pl-10.5">
      <div className="apple-card overflow-hidden rounded-2xl">
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="flex w-full items-center justify-between gap-2 px-3.5 py-2 text-left text-xs transition hover:bg-[var(--bg-subtle)]/70"
        >
          <div className="flex min-w-0 items-center gap-2">
            {hasErrors ? (
              <AlertTriangle className="h-3.5 w-3.5 shrink-0 text-[var(--warn-vivid)]" />
            ) : (
              <CheckCircle2 className="h-3.5 w-3.5 shrink-0 text-[var(--chem-vivid)]" />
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
          <div className="space-y-2 border-t border-[var(--border-default)] bg-[var(--bg-canvas)]/65 p-3 text-xs">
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
                  className="rounded-xl border border-[var(--border-default)] bg-[var(--bg-surface)] p-2.5"
                >
                  <div className="mb-1.5 flex items-center gap-1.5 font-mono text-[11px] font-semibold text-[var(--text-primary)]">
                    {req ? (
                      <Code2 className="h-3.5 w-3.5 text-[var(--accent)]" />
                    ) : (
                      <Wrench className="h-3 w-3 text-[var(--text-muted)]" />
                    )}
                    <span>{call.name}</span>
                  </div>
                  {req && typeof req.code === "string" ? (
                    <pre className="max-h-48 overflow-auto rounded-lg bg-[var(--bg-subtle)] p-2.5 font-mono text-[11px] leading-relaxed">
                      {req.code}
                    </pre>
                  ) : (
                    <pre className="max-h-32 overflow-auto rounded-lg bg-[var(--bg-subtle)] p-2.5 font-mono text-[11px] text-[var(--text-secondary)]">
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
                    "rounded-xl border p-2.5",
                    result.status === "error"
                      ? "border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)]"
                      : "border-[var(--border-default)] bg-[var(--bg-surface)]",
                  )}
                >
                  <div className="mb-1.5 flex items-center justify-between font-mono text-[11px]">
                    <span className="font-medium text-[var(--text-primary)]">
                      {result.name ?? "tool"}
                    </span>
                    <span
                      className={cn(
                        "rounded-full px-2 py-0.25 text-[10px] font-medium",
                        result.status === "error"
                          ? "bg-[var(--danger-soft)] text-[var(--danger)]"
                          : "bg-[var(--chem-soft)] text-[var(--chem)]",
                      )}
                    >
                      {result.status}
                    </span>
                  </div>
                  <pre className="max-h-40 overflow-auto whitespace-pre-wrap break-all rounded-lg bg-[var(--bg-subtle)] p-2.5 font-mono text-[11px] text-[var(--text-secondary)]">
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
              className="overflow-hidden rounded-2xl border border-[var(--border-default)] bg-white p-2.5 shadow-[var(--shadow-card)]"
            >
              <img
                src={api.artifactUrl(threadId, file.artifact_id)}
                alt={file.filename}
                className="max-h-64 w-full object-contain"
              />
              <figcaption className="mt-1.5 truncate px-1 font-mono text-[11px] font-medium text-[#515154]">
                {file.filename}
              </figcaption>
            </figure>
          ))}
        </div>
      )}
    </div>
  );
}
