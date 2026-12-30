import { Sparkles, X } from "lucide-react";
import { useEffect, useState, type FormEvent } from "react";

import {
  parsePastedSmilesToCsv,
  SAMPLE_PASTE_TEXT,
} from "../../lib/smilesImport.ts";

interface PasteSmilesModalProps {
  uploading: boolean;
  serverError: string | null;
  onClose: () => void;
  onUploadFile: (file: File) => Promise<void>;
}

export function PasteSmilesModal({
  uploading,
  serverError,
  onClose,
  onUploadFile,
}: PasteSmilesModalProps) {
  const [text, setText] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape" && !uploading) {
        onClose();
      }
    };
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose, uploading]);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    let csv: string;
    try {
      csv = parsePastedSmilesToCsv(text).csv;
    } catch (err) {
      setLocalError(err instanceof Error ? err.message : "输入格式无效。");
      return;
    }
    setLocalError(null);
    const file = new File([csv], "pasted-molecules.csv", {
      type: "text/csv;charset=utf-8",
    });
    try {
      await onUploadFile(file);
      onClose();
    } catch {
      // Server upload error is surfaced via serverError prop.
    }
  };

  const activeError = localError ?? serverError;

  return (
    <div
      onClick={() => {
        if (!uploading) {
          onClose();
        }
      }}
      className="apple-backdrop-animate fixed inset-0 z-50 flex items-center justify-center bg-black/35 p-4 backdrop-blur-sm"
    >
      <div
        onClick={(e) => e.stopPropagation()}
        className="apple-sheet-animate w-full max-w-lg overflow-hidden rounded-3xl border border-[var(--border-strong)] bg-[var(--bg-surface)] shadow-[var(--shadow-floating)]"
      >
        <div className="apple-glass flex items-center justify-between border-b border-[var(--border-default)] px-5 py-3.5">
          <h3 className="text-sm font-semibold tracking-tight text-[var(--text-primary)]">
            粘贴 SMILES 快速导入
          </h3>
          <button
            type="button"
            disabled={uploading}
            onClick={onClose}
            className="inline-flex h-7 w-7 items-center justify-center rounded-full bg-[var(--bg-subtle)] text-[var(--text-secondary)] transition hover:text-[var(--text-primary)] active:scale-95 disabled:opacity-50"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>

        <form onSubmit={(e) => void handleSubmit(e)} className="space-y-3.5 p-5">
          <div className="flex items-center justify-between gap-2">
            <label className="text-xs font-medium text-[var(--text-secondary)]">
              每行一条 <code className="font-mono">SMILES</code> 或{" "}
              <code className="font-mono">分子ID,SMILES</code>（支持逗号 / Tab / 空格分隔）
            </label>
            <button
              type="button"
              onClick={() => {
                setText(SAMPLE_PASTE_TEXT);
                setLocalError(null);
              }}
              className="inline-flex shrink-0 items-center gap-1 rounded-full bg-[var(--accent-soft)] px-2.5 py-1 text-[11px] font-medium text-[var(--accent)] transition hover:opacity-90 active:scale-95"
            >
              <Sparkles className="h-3 w-3" />
              填入示例
            </button>
          </div>

          <textarea
            rows={7}
            value={text}
            disabled={uploading}
            onChange={(e) => {
              setText(e.target.value);
              if (localError !== null) {
                setLocalError(null);
              }
            }}
            placeholder={
              "ASPIRIN,CC(=O)Oc1ccccc1C(=O)O\nCAFFEINE,Cn1cnc2c1c(=O)n(C)c(=O)n2C\nCCO"
            }
            className="w-full resize-y rounded-2xl border border-[var(--border-strong)] bg-[var(--bg-canvas)] p-3 font-mono text-xs leading-relaxed text-[var(--text-primary)] outline-none transition focus:border-[var(--accent)] focus:bg-[var(--bg-surface)] focus:ring-3 focus:ring-[var(--accent)]/15"
          />

          <p className="text-[11px] text-[var(--text-muted)]">
            系统会自动组装为标准 CSV 并通过后端校验生成临时数据集，导入后自动挂载到当前会话并打开预览。
          </p>

          {activeError !== null && (
            <div className="rounded-xl border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] px-3 py-2 text-xs text-[var(--danger)]">
              {activeError}
            </div>
          )}

          <div className="flex items-center justify-end gap-2 pt-1">
            <button
              type="button"
              disabled={uploading}
              onClick={onClose}
              className="h-9 rounded-full bg-[var(--bg-subtle)] px-4 text-xs font-medium text-[var(--text-secondary)] transition hover:text-[var(--text-primary)] active:scale-95 disabled:opacity-50"
            >
              取消
            </button>
            <button
              type="submit"
              disabled={uploading || !text.trim()}
              className="h-9 rounded-full bg-[var(--accent)] px-4 text-xs font-semibold text-white shadow-xs transition hover:bg-[var(--accent-hover)] active:scale-95 disabled:cursor-not-allowed disabled:opacity-50"
            >
              {uploading ? "正在导入..." : "校验并导入"}
            </button>
          </div>
        </form>
      </div>
    </div>
  );
}
