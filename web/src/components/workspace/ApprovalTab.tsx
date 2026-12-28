import { useQuery } from "@tanstack/react-query";
import {
  AlertTriangle,
  BookmarkCheck,
  Check,
  ChevronDown,
  ChevronRight,
  Loader2,
  Pencil,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  Trash2,
} from "lucide-react";
import { useEffect, useMemo, useState } from "react";

import { api } from "../../lib/api.ts";
import {
  buildApprovalDecisionPayload,
  createEditableCandidates,
  type EditableCandidate,
} from "../../lib/approval.ts";
import { cn } from "../../lib/cn.ts";
import type {
  ApprovalDecision,
  LipinskiThresholds,
  PendingApproval,
} from "../../types/api.ts";
import { MoleculeEditorModal } from "./MoleculeEditorModal.tsx";
import { cleanRdkitSvg } from "./MoleculeSvgCard.tsx";
import { PropertyRadarChart } from "./PropertyRadarChart.tsx";

interface ApprovalTabProps {
  pendingApproval: PendingApproval | null;
  submitting: boolean;
  submitError: string | null;
  onSubmitDecision: (decision: ApprovalDecision) => Promise<void>;
}

export function ApprovalTab({
  pendingApproval,
  submitting,
  submitError,
  onSubmitDecision,
}: ApprovalTabProps) {
  const [candidates, setCandidates] = useState<EditableCandidate[]>([]);
  const [focusedId, setFocusedId] = useState<string | null>(null);
  const [editingCandidateId, setEditingCandidateId] = useState<string | null>(
    null,
  );
  const [showRationale, setShowRationale] = useState(false);

  const [saveTemplate, setSaveTemplate] = useState(false);
  const [templateExpanded, setTemplateExpanded] = useState(false);
  const [target, setTarget] = useState("KRAS G12C");
  const [maxMw, setMaxMw] = useState("500");
  const [maxLogp, setMaxLogp] = useState("5");
  const [maxHbd, setMaxHbd] = useState("5");
  const [maxHba, setMaxHba] = useState("10");
  const [maxViolations, setMaxViolations] = useState("0");
  const [searchTermsText, setSearchTermsText] = useState("");
  const [localError, setLocalError] = useState<string | null>(null);

  useEffect(() => {
    if (pendingApproval === null) {
      setCandidates([]);
      setFocusedId(null);
      setEditingCandidateId(null);
      setLocalError(null);
      return;
    }
    const initial = createEditableCandidates(pendingApproval.proposal.analogs);
    setCandidates(initial);
    setFocusedId(initial[0]?.id ?? null);
    const tpl = pendingApproval.proposal.suggested_template;
    setTarget(tpl.target);
    setMaxMw(String(tpl.thresholds.max_mw));
    setMaxLogp(String(tpl.thresholds.max_logp));
    setMaxHbd(String(tpl.thresholds.max_hbd));
    setMaxHba(String(tpl.thresholds.max_hba));
    setMaxViolations(String(tpl.thresholds.max_violations));
    setSearchTermsText(tpl.search_terms.join("\n"));
    setSaveTemplate(false);
    setTemplateExpanded(false);
    setLocalError(null);
  }, [pendingApproval]);

  const currentThresholds: LipinskiThresholds = useMemo(
    () => ({
      max_mw:
        Number.isFinite(Number(maxMw)) && Number(maxMw) > 0
          ? Number(maxMw)
          : 500,
      max_logp: Number.isFinite(Number(maxLogp)) ? Number(maxLogp) : 5,
      max_hbd:
        Number.isInteger(Number(maxHbd)) && Number(maxHbd) >= 0
          ? Number(maxHbd)
          : 5,
      max_hba:
        Number.isInteger(Number(maxHba)) && Number(maxHba) >= 0
          ? Number(maxHba)
          : 10,
      max_violations:
        Number.isInteger(Number(maxViolations)) &&
        Number(maxViolations) >= 0 &&
        Number(maxViolations) <= 4
          ? Number(maxViolations)
          : 0,
    }),
    [maxHba, maxHbd, maxLogp, maxMw, maxViolations],
  );

  const parent = pendingApproval?.proposal.parent ?? null;
  const allSmiles = useMemo(() => {
    if (parent === null) {
      return [];
    }
    return Array.from(
      new Set([
        parent.smiles,
        ...candidates.map((c) => c.smiles.trim()).filter(Boolean),
      ]),
    );
  }, [candidates, parent]);

  const svgQuery = useQuery({
    queryKey: ["approval-batch-svg", parent?.smiles, allSmiles],
    queryFn: () =>
      api.batchSvg({
        smiles: allSmiles,
        reference_smiles: parent?.smiles ?? null,
        width: 240,
        height: 150,
      }),
    enabled: parent !== null && allSmiles.length > 0,
    staleTime: 5 * 60 * 1000,
  });

  const svgBySmiles = useMemo(() => {
    const map = new Map<
      string,
      { valid: boolean; svg: string | null; diffAtoms: number }
    >();
    for (const item of svgQuery.data?.items ?? []) {
      map.set(item.smiles, {
        valid: item.valid,
        svg: item.svg,
        diffAtoms: item.highlighted_atoms.length,
      });
    }
    return map;
  }, [svgQuery.data]);

  const focusedCandidate =
    candidates.find((c) => c.id === focusedId) ??
    candidates.find((c) => c.selected) ??
    candidates[0] ??
    null;

  const focusedEdited =
    focusedCandidate !== null &&
    focusedCandidate.smiles.trim() !== focusedCandidate.originalSmiles;

  const focusedLivePreview = useQuery({
    queryKey: [
      "approval-focus-preview",
      focusedCandidate?.smiles.trim(),
      parent?.smiles,
      currentThresholds,
    ],
    queryFn: () =>
      api.previewMolecule({
        smiles: focusedCandidate!.smiles.trim(),
        reference_smiles: parent!.smiles,
        thresholds: currentThresholds,
        width: 240,
        height: 150,
      }),
    enabled:
      parent !== null &&
      focusedCandidate !== null &&
      focusedCandidate.smiles.trim().length > 0 &&
      (focusedEdited || focusedCandidate.baseProperties === null),
  });

  if (pendingApproval === null || parent === null) {
    return (
      <div className="px-4 py-14 text-center">
        <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-[var(--chem-soft)] text-[var(--chem)]">
          <ShieldCheck className="h-5 w-5" />
        </div>
        <p className="text-[13px] font-semibold text-[var(--text-primary)]">
          当前无待审批的分子改造方案
        </p>
        <p className="mt-1.5 text-[11.5px] leading-relaxed text-[var(--text-muted)]">
          当 MolAnalyst 为高 LogP 先导分子枚举类似物并触发子图级 <code>interrupt()</code> 暂停时，审批工作台将自动呈现母核与类似物的 2D 差异高亮结构、6 维性质雷达图及模板沉淀。
        </p>
      </div>
    );
  }

  const editingCandidate =
    editingCandidateId === null
      ? null
      : candidates.find((c) => c.id === editingCandidateId) ?? null;

  const radarTargetProps =
    focusedEdited || focusedCandidate?.baseProperties === null
      ? focusedLivePreview.data?.properties ?? null
      : focusedCandidate?.baseProperties ?? null;

  const selectedCount = candidates.filter((c) => c.selected).length;

  const updateCandidate = (
    id: string,
    patch: Partial<EditableCandidate>,
  ) => {
    setCandidates((prev) =>
      prev.map((item) => (item.id === id ? { ...item, ...patch } : item)),
    );
  };

  const addCustomCandidate = () => {
    const id = `custom-${Date.now()}`;
    const created: EditableCandidate = {
      id,
      originalSmiles: "",
      smiles: parent.smiles,
      selected: true,
      ruleDescription: "自定义改造分子",
      recommended: false,
      isCustom: true,
      baseProperties: null,
      deltaLogp: null,
      painsAlerts: [],
    };
    setCandidates((prev) => [...prev, created]);
    setFocusedId(id);
    setEditingCandidateId(id);
  };

  const handleSubmit = async () => {
    const { decision, error } = buildApprovalDecisionPayload(
      candidates,
      saveTemplate,
      {
        target,
        thresholds: currentThresholds,
        search_terms: searchTermsText
          .split(/\r?\n/)
          .map((line) => line.trim())
          .filter(Boolean),
      },
    );
    if (error !== null || decision === null) {
      setLocalError(error ?? "审批数据无效。");
      return;
    }
    setLocalError(null);
    await onSubmitDecision(decision);
  };

  const parentSvg = svgBySmiles.get(parent.smiles);

  return (
    <div className="space-y-3 px-3.5 pb-5 pt-1.5">
      {/* Header notice */}
      <div className="rounded-2xl border border-[var(--warn-vivid)]/35 bg-[var(--warn-soft)] p-3.5 text-xs text-[var(--text-primary)]">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-1.5 font-semibold text-[var(--warn)]">
            <AlertTriangle className="h-4 w-4 shrink-0" />
            <span>分子改造人工审批（已暂停待确认）</span>
          </div>
          <span className="tabular-nums rounded-full bg-[var(--warn-vivid)]/18 px-2.5 py-0.5 text-[10px] font-semibold text-[var(--warn)]">
            已选 {selectedCount} 项
          </span>
        </div>
        <p className="mt-1 text-[11px] leading-relaxed text-[var(--text-secondary)]">
          勾选或编辑待批准的 SMILES（提交后由 RDKit 重新计算理化描述符与 Lipinski/PAINS，无需重跑前序 LLM 排序）。
        </p>
      </div>

      {/* Parent reference card */}
      <div className="apple-card rounded-2xl p-3">
        <div className="mb-2 flex items-center justify-between text-xs">
          <span className="font-semibold text-[var(--text-primary)]">
            母核先导分子（基准）
          </span>
          <span className="tabular-nums font-mono text-[10px] text-[var(--text-secondary)]">
            MW {parent.mw.toFixed(1)} · LogP {parent.logp.toFixed(3)} · QED{" "}
            {parent.qed.toFixed(3)}
          </span>
        </div>
        <div className="flex items-center gap-3">
          <div className="flex h-24 w-36 shrink-0 items-center justify-center overflow-hidden rounded-xl border border-black/[0.06] bg-white p-1">
            {parentSvg?.svg ? (
              <div
                className="h-full w-full [&_svg]:h-full [&_svg]:w-full"
                dangerouslySetInnerHTML={{
                  __html: cleanRdkitSvg(parentSvg.svg),
                }}
              />
            ) : (
              <Loader2 className="h-4 w-4 animate-spin text-[#86868B]" />
            )}
          </div>
          <div className="min-w-0 flex-1 space-y-1.5 text-[11px]">
            <div
              title={parent.smiles}
              className="truncate rounded-lg bg-[var(--bg-subtle)] px-2.5 py-1 font-mono text-[10px] text-[var(--text-primary)]"
            >
              {parent.smiles}
            </div>
            <div className="tabular-nums grid grid-cols-3 gap-1 text-[10px] text-[var(--text-secondary)]">
              <span>TPSA {parent.tpsa.toFixed(1)}</span>
              <span>HBD {parent.hbd}</span>
              <span>HBA {parent.hba}</span>
            </div>
          </div>
        </div>

        {pendingApproval.proposal.rationale && (
          <div className="mt-2.5 border-t border-[var(--border-default)] pt-2">
            <button
              type="button"
              onClick={() => setShowRationale((v) => !v)}
              className="inline-flex items-center gap-1 text-[11px] font-medium text-[var(--accent)]"
            >
              {showRationale ? (
                <ChevronDown className="h-3.5 w-3.5" />
              ) : (
                <ChevronRight className="h-3.5 w-3.5" />
              )}
              查看模型排序说明
            </button>
            {showRationale && (
              <p className="mt-1.5 whitespace-pre-wrap text-[11px] leading-relaxed text-[var(--text-secondary)]">
                {pendingApproval.proposal.rationale}
              </p>
            )}
          </div>
        )}
      </div>

      {/* Live 6D Property Radar Chart */}
      {radarTargetProps !== null && focusedCandidate !== null && (
        <PropertyRadarChart
          parent={parent}
          target={radarTargetProps}
          targetLabel={
            focusedCandidate.isCustom
              ? "自定义候选"
              : focusedCandidate.ruleDescription
          }
          thresholds={currentThresholds}
        />
      )}

      {/* Candidate analog list */}
      <div className="space-y-2">
        <div className="flex items-center justify-between px-0.5">
          <span className="text-xs font-semibold text-[var(--text-primary)]">
            候选类似物清单（差异官能团自动高亮）
          </span>
          <button
            type="button"
            onClick={addCustomCandidate}
            className="inline-flex items-center gap-1 rounded-full bg-[var(--accent-soft)] px-2.5 py-0.75 text-[11px] font-medium text-[var(--accent)] transition hover:bg-[var(--accent)] hover:text-white active:scale-95"
          >
            <Plus className="h-3 w-3" />
            自定义分子
          </button>
        </div>

        {candidates.map((cand, index) => {
          const trimmed = cand.smiles.trim();
          const edited = !cand.isCustom && trimmed !== cand.originalSmiles;
          const rendered = svgBySmiles.get(trimmed);
          const isFocused = focusedCandidate?.id === cand.id;
          const invalidLocal = rendered !== undefined && !rendered.valid;

          return (
            <div
              key={cand.id}
              onClick={() => setFocusedId(cand.id)}
              className={cn(
                "apple-card cursor-pointer rounded-2xl p-3 text-xs transition-all",
                cand.selected && "ring-[1.5px] ring-[var(--chem-vivid)]/55",
                !cand.selected && isFocused && "ring-[1.5px] ring-[var(--accent)]/40",
              )}
            >
              <div className="flex items-start justify-between gap-2">
                <label
                  className="flex min-w-0 cursor-pointer items-center gap-2"
                  onClick={(e) => e.stopPropagation()}
                >
                  <button
                    type="button"
                    role="checkbox"
                    aria-checked={cand.selected}
                    onClick={() =>
                      updateCandidate(cand.id, { selected: !cand.selected })
                    }
                    className={cn(
                      "flex h-4.5 w-4.5 shrink-0 items-center justify-center rounded-[6px] border transition",
                      cand.selected
                        ? "border-[var(--chem)] bg-[var(--chem)] text-white"
                        : "border-[var(--border-strong)] bg-[var(--bg-surface)]",
                    )}
                  >
                    {cand.selected && <Check className="h-3 w-3 stroke-[2.5]" />}
                  </button>
                  <span className="truncate font-semibold text-[var(--text-primary)]">
                    #{index + 1} · {cand.ruleDescription}
                  </span>
                </label>

                <div className="flex shrink-0 items-center gap-1">
                  {cand.recommended && (
                    <span className="rounded-full bg-[var(--accent-soft)] px-2 py-0.25 text-[10px] font-medium text-[var(--accent)]">
                      推荐
                    </span>
                  )}
                  {edited && (
                    <span className="rounded-full bg-[var(--warn-soft)] px-2 py-0.25 text-[10px] font-medium text-[var(--warn)]">
                      已编辑
                    </span>
                  )}
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation();
                      setFocusedId(cand.id);
                      setEditingCandidateId(cand.id);
                    }}
                    className="inline-flex items-center gap-1 rounded-full bg-[var(--bg-subtle)] px-2.5 py-0.5 text-[10px] font-medium text-[var(--accent)] transition hover:bg-[var(--accent-soft)] active:scale-95"
                  >
                    <Pencil className="h-2.5 w-2.5" />
                    结构对比编辑
                  </button>
                  {cand.isCustom && (
                    <button
                      type="button"
                      onClick={(e) => {
                        e.stopPropagation();
                        setCandidates((prev) =>
                          prev.filter((item) => item.id !== cand.id),
                        );
                      }}
                      className="inline-flex h-5.5 w-5.5 items-center justify-center rounded-md text-[var(--text-muted)] transition hover:bg-[var(--danger-soft)] hover:text-[var(--danger)]"
                    >
                      <Trash2 className="h-3 w-3" />
                    </button>
                  )}
                </div>
              </div>

              <div className="mt-2.5 flex gap-3">
                <div className="relative flex h-24 w-36 shrink-0 items-center justify-center overflow-hidden rounded-xl border border-black/[0.06] bg-white p-1">
                  {invalidLocal ? (
                    <span className="px-1 text-center text-[10px] text-[#D70015]">
                      非法 SMILES
                    </span>
                  ) : rendered?.svg ? (
                    <div
                      className="h-full w-full [&_svg]:h-full [&_svg]:w-full"
                      dangerouslySetInnerHTML={{
                        __html: cleanRdkitSvg(rendered.svg),
                      }}
                    />
                  ) : (
                    <Loader2 className="h-4 w-4 animate-spin text-[#86868B]" />
                  )}
                  {rendered && rendered.diffAtoms > 0 && (
                    <span className="tabular-nums absolute bottom-1 right-1 inline-flex items-center gap-0.5 rounded-full bg-[#248A3D]/90 px-1.5 py-0.25 text-[9px] font-medium text-white">
                      <Sparkles className="h-2.5 w-2.5" />
                      {rendered.diffAtoms} 处改动
                    </span>
                  )}
                </div>

                <div className="min-w-0 flex-1 space-y-1.5">
                  <input
                    type="text"
                    value={cand.smiles}
                    spellCheck={false}
                    onClick={(e) => e.stopPropagation()}
                    onChange={(e) =>
                      updateCandidate(cand.id, { smiles: e.target.value })
                    }
                    className={cn(
                      "h-8 w-full rounded-lg border bg-[var(--bg-canvas)] px-2.5 font-mono text-[11px] text-[var(--text-primary)] outline-none transition",
                      invalidLocal
                        ? "border-[var(--danger-vivid)]"
                        : "border-[var(--border-default)] focus:border-[var(--accent)] focus:bg-[var(--bg-surface)] focus:ring-2 focus:ring-[var(--accent)]/15",
                    )}
                  />

                  {cand.baseProperties && !edited ? (
                    <div className="tabular-nums flex flex-wrap items-center gap-x-2 gap-y-0.5 font-mono text-[10px] text-[var(--text-secondary)]">
                      <span>MW {cand.baseProperties.mw.toFixed(1)}</span>
                      <span>LogP {cand.baseProperties.logp.toFixed(2)}</span>
                      {cand.deltaLogp !== null && (
                        <span className="font-semibold text-[var(--chem)]">
                          ΔLogP {cand.deltaLogp >= 0 ? "+" : ""}
                          {cand.deltaLogp.toFixed(2)}
                        </span>
                      )}
                      <span>QED {cand.baseProperties.qed.toFixed(3)}</span>
                      <span>
                        PAINS:{" "}
                        {cand.painsAlerts.length > 0
                          ? cand.painsAlerts.join("、")
                          : "无"}
                      </span>
                    </div>
                  ) : (
                    <div className="text-[10px] leading-relaxed text-[var(--text-muted)]">
                      点击「结构对比编辑」实时预检编辑后的描述符与雷达图，或在提交审批时由后端 RDKit 权威重算。
                    </div>
                  )}
                </div>
              </div>
            </div>
          );
        })}
      </div>

      {/* Optional screening template persistence */}
      <div className="apple-card rounded-2xl p-3.5 text-xs">
        <div className="flex items-center justify-between gap-2">
          <label className="inline-flex cursor-pointer items-center gap-2 font-medium text-[var(--text-primary)]">
            <input
              type="checkbox"
              checked={saveTemplate}
              onChange={(e) => {
                setSaveTemplate(e.target.checked);
                if (e.target.checked) {
                  setTemplateExpanded(true);
                }
              }}
              className="rounded border-[var(--border-strong)] accent-[var(--accent)]"
            />
            <BookmarkCheck className="h-3.5 w-3.5 text-[var(--chem)]" />
            <span>保存为靶点长期记忆筛选模板</span>
          </label>

          <button
            type="button"
            onClick={() => setTemplateExpanded((v) => !v)}
            className="inline-flex items-center gap-0.5 text-[11px] text-[var(--text-muted)] hover:text-[var(--text-primary)]"
          >
            {templateExpanded ? "收起参数" : "调整阈值"}
            {templateExpanded ? (
              <ChevronDown className="h-3.5 w-3.5" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5" />
            )}
          </button>
        </div>

        {templateExpanded && (
          <div className="mt-3 space-y-2.5 border-t border-[var(--border-default)] pt-3">
            <div>
              <label className="mb-1 block text-[11px] text-[var(--text-secondary)]">
                靶点名称
              </label>
              <input
                type="text"
                value={target}
                onChange={(e) => setTarget(e.target.value)}
                className="h-8 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 font-mono text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
              />
            </div>

            <div className="tabular-nums grid grid-cols-2 gap-2">
              <div>
                <label className="mb-1 block text-[11px] text-[var(--text-secondary)]">
                  MW 上限 (Da)
                </label>
                <input
                  type="number"
                  step="any"
                  value={maxMw}
                  onChange={(e) => setMaxMw(e.target.value)}
                  className="h-8 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-[var(--text-secondary)]">
                  LogP 上限
                </label>
                <input
                  type="number"
                  step="any"
                  value={maxLogp}
                  onChange={(e) => setMaxLogp(e.target.value)}
                  className="h-8 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
                />
              </div>
            </div>

            <div className="tabular-nums grid grid-cols-3 gap-2">
              <div>
                <label className="mb-1 block text-[11px] text-[var(--text-secondary)]">
                  HBD
                </label>
                <input
                  type="number"
                  min={0}
                  value={maxHbd}
                  onChange={(e) => setMaxHbd(e.target.value)}
                  className="h-8 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-primary)] outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-[var(--text-secondary)]">
                  HBA
                </label>
                <input
                  type="number"
                  min={0}
                  value={maxHba}
                  onChange={(e) => setMaxHba(e.target.value)}
                  className="h-8 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-primary)] outline-none"
                />
              </div>
              <div>
                <label className="mb-1 block text-[11px] text-[var(--text-secondary)]">
                  允许违规
                </label>
                <input
                  type="number"
                  min={0}
                  max={4}
                  value={maxViolations}
                  onChange={(e) => setMaxViolations(e.target.value)}
                  className="h-8 w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] px-2.5 text-xs text-[var(--text-primary)] outline-none"
                />
              </div>
            </div>

            <div>
              <label className="mb-1 block text-[11px] text-[var(--text-secondary)]">
                检索词（每行一项）
              </label>
              <textarea
                rows={2}
                value={searchTermsText}
                onChange={(e) => setSearchTermsText(e.target.value)}
                className="w-full rounded-lg border border-[var(--border-strong)] bg-[var(--bg-canvas)] p-2.5 text-xs text-[var(--text-primary)] outline-none focus:border-[var(--accent)]"
              />
            </div>
          </div>
        )}
      </div>

      {/* Validation & server errors */}
      {(localError ??
        submitError ??
        pendingApproval.proposal.validation_error) && (
        <div className="rounded-2xl border border-[var(--danger-vivid)]/25 bg-[var(--danger-soft)] px-3.5 py-2.5 text-xs text-[var(--danger)]">
          {localError ?? submitError ?? pendingApproval.proposal.validation_error}
        </div>
      )}

      {/* Submit button */}
      <button
        type="button"
        disabled={submitting || selectedCount === 0}
        onClick={() => void handleSubmit()}
        className="inline-flex h-10.5 w-full items-center justify-center gap-1.5 rounded-2xl bg-[#248A3D] px-4 text-xs font-semibold text-white shadow-[0_2px_8px_rgba(36,138,61,0.28)] transition hover:bg-[#1E7A34] active:scale-[0.99] disabled:cursor-not-allowed disabled:opacity-50 dark:bg-[#30D158] dark:text-[#071C0D] dark:hover:bg-[#39DF62]"
      >
        {submitting ? (
          <>
            <Loader2 className="h-4 w-4 animate-spin" />
            正在校验 SMILES 并恢复工作流...
          </>
        ) : (
          <>
            <Send className="h-3.5 w-3.5" />
            提交审批并重算性质（已选 {selectedCount} 个分子）
          </>
        )}
      </button>

      {editingCandidate !== null && (
        <MoleculeEditorModal
          title={editingCandidate.ruleDescription}
          initialSmiles={editingCandidate.smiles}
          originalSmiles={editingCandidate.originalSmiles || parent.smiles}
          parent={parent}
          thresholds={currentThresholds}
          onClose={() => setEditingCandidateId(null)}
          onApply={(nextSmiles) => {
            updateCandidate(editingCandidate.id, {
              smiles: nextSmiles,
              selected: true,
            });
            setEditingCandidateId(null);
          }}
        />
      )}
    </div>
  );
}
