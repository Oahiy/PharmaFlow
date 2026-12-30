import { AlertTriangle, RotateCcw } from "lucide-react";
import { Component, type ErrorInfo, type ReactNode } from "react";

interface ErrorBoundaryProps {
  children: ReactNode;
}

interface ErrorBoundaryState {
  error: Error | null;
}

export class ErrorBoundary extends Component<
  ErrorBoundaryProps,
  ErrorBoundaryState
> {
  state: ErrorBoundaryState = { error: null };

  static getDerivedStateFromError(error: Error): ErrorBoundaryState {
    return { error };
  }

  componentDidCatch(error: Error, info: ErrorInfo) {
    console.error("PharmaFlow workbench render error:", error, info);
  }

  render() {
    if (this.state.error === null) {
      return this.props.children;
    }
    return (
      <div className="flex h-screen w-screen items-center justify-center bg-[var(--bg-grouped)] p-6 text-[var(--text-primary)]">
        <div className="apple-card w-full max-w-md rounded-3xl p-6 text-center shadow-[var(--shadow-floating)]">
          <div className="mx-auto mb-3.5 flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--danger-soft)] text-[var(--danger)]">
            <AlertTriangle className="h-5 w-5" />
          </div>
          <h1 className="text-base font-semibold tracking-tight">
            工作台界面发生渲染异常
          </h1>
          <p className="mt-2 break-words rounded-xl bg-[var(--bg-subtle)] px-3 py-2 font-mono text-[11px] text-[var(--text-secondary)]">
            {this.state.error.message || "未知前端错误"}
          </p>
          <p className="mt-2.5 text-xs text-[var(--text-muted)]">
            已保存的会话历史与审批检查点仍安全存储在本地数据库中，不会丢失。
          </p>
          <div className="mt-4 flex items-center justify-center gap-2">
            <button
              type="button"
              onClick={() => this.setState({ error: null })}
              className="inline-flex h-9 items-center gap-1.5 rounded-full bg-[var(--bg-subtle)] px-4 text-xs font-medium text-[var(--text-primary)] transition hover:opacity-90 active:scale-95"
            >
              重试恢复
            </button>
            <button
              type="button"
              onClick={() => window.location.reload()}
              className="inline-flex h-9 items-center gap-1.5 rounded-full bg-[var(--accent)] px-4 text-xs font-semibold text-white shadow-xs transition hover:bg-[var(--accent-hover)] active:scale-95"
            >
              <RotateCcw className="h-3.5 w-3.5" />
              刷新页面
            </button>
          </div>
        </div>
      </div>
    );
  }
}
