import type {
  AEComparisonPayload,
  AnalogComparison,
  HistoryMessage,
} from "../types/api.ts";
import { extractAttachedDataset } from "./citations.ts";
import { ATTRIBUTION_LABELS, SEVERITY_LABELS } from "./evidence.ts";
import type { ChemistryWorkspaceData } from "./molecules.ts";

export interface ReportExportInput {
  title: string;
  threadId: string;
  userId: string;
  exportedAt?: string;
  messages: HistoryMessage[];
  aeComparison: AEComparisonPayload | null;
  analogComparisons: AnalogComparison[];
  chemistry: ChemistryWorkspaceData;
}

function messageText(
  content: string | Array<string | Record<string, unknown>>,
): string {
  if (typeof content === "string") {
    return content;
  }
  return content
    .map((block) =>
      typeof block === "string"
        ? block
        : typeof block.text === "string"
          ? block.text
          : "",
    )
    .join("");
}

/** Generate a self-contained archival Markdown report for the current session. */
export function buildSessionMarkdownReport(input: ReportExportInput): string {
  const timestamp = input.exportedAt ?? new Date().toISOString();
  const sections: string[] = [
    `# ${input.title}`,
    "",
    `- **会话 ID**：\`${input.threadId}\``,
    `- **用户空间**：\`${input.userId}\``,
    `- **导出时间**：${timestamp}`,
    "",
    "---",
    "",
    "## 对话与分析结论",
    "",
  ];

  let turn = 0;
  for (const msg of input.messages) {
    if (msg.role === "human") {
      turn += 1;
      const { prompt, datasetId } = extractAttachedDataset(
        messageText(msg.content),
      );
      sections.push(`### 第 ${turn} 轮提问`);
      sections.push("");
      sections.push(prompt);
      if (datasetId !== null) {
        sections.push("");
        sections.push(`> 绑定数据集：\`${datasetId}\``);
      }
      sections.push("");
      continue;
    }

    if (
      msg.role === "ai" &&
      msg.tool_calls.length === 0 &&
      msg.invalid_tool_calls.length === 0
    ) {
      const text = messageText(msg.content).trim();
      if (text) {
        sections.push("#### 分析答复");
        sections.push("");
        sections.push(text);
        sections.push("");
      }
    }
  }

  if (input.aeComparison !== null && input.aeComparison.records.length > 0) {
    sections.push("---");
    sections.push("");
    sections.push("## 附录 A：临床安全性证据核查与引句溯源");
    sections.push("");
    sections.push(
      "| 药物 | 来源 | 试验 | 组别 | 口径 | 发生率 | 95% CI |",
    );
    sections.push("| --- | --- | --- | --- | --- | ---: | ---: |");
    for (const rec of input.aeComparison.records) {
      const scope = `${SEVERITY_LABELS[rec.severity]} / ${
        rec.attribution ? ATTRIBUTION_LABELS[rec.attribution] : "未说明"
      }`;
      const rateText =
        rec.affected !== null && rec.sample_size !== null
          ? `${(rec.rate * 100).toFixed(1)}% (${rec.affected}/${rec.sample_size})`
          : `${(rec.rate * 100).toFixed(1)}%`;
      const ciText = rec.interval_95
        ? `${(rec.interval_95[0] * 100).toFixed(1)}%–${(rec.interval_95[1] * 100).toFixed(1)}%`
        : "—";
      sections.push(
        `| ${rec.drug} | ${rec.source_id} | ${rec.trial_name ?? rec.trial_id ?? "—"} | ${rec.arm} | ${scope} | ${rateText} | ${ciText} |`,
      );
    }
    sections.push("");
    sections.push("### 原文逐字引句");
    sections.push("");
    for (const rec of input.aeComparison.records) {
      sections.push(`- **${rec.drug} (${rec.source_id})**：${rec.quote}`);
    }
    sections.push("");
  }

  if (input.analogComparisons.length > 0) {
    sections.push("---");
    sections.push("");
    sections.push("## 附录 B：人工审批分子改造前后性质对比");
    sections.push("");
    for (const comp of input.analogComparisons) {
      const t = comp.thresholds;
      sections.push(
        `筛选阈值：MW ≤ ${t.max_mw} Da、LogP ≤ ${t.max_logp}、HBD ≤ ${t.max_hbd}、HBA ≤ ${t.max_hba}、允许违规 ≤ ${t.max_violations}。`,
      );
      sections.push("");
      sections.push(
        "| 角色 | SMILES | MW (Da) | LogP | ΔLogP | TPSA (Å²) | QED | 筛选结论 |",
      );
      sections.push("| --- | --- | ---: | ---: | ---: | ---: | ---: | --- |");
      sections.push(
        `| 母核 | \`${comp.parent.smiles}\` | ${comp.parent.mw.toFixed(2)} | ${comp.parent.logp.toFixed(3)} | — | ${comp.parent.tpsa.toFixed(2)} | ${comp.parent.qed.toFixed(3)} | 基准 |`,
      );
      for (const row of comp.approved) {
        const role = row.edited ? "人工编辑后批准" : "已批准";
        const delta = `${row.delta_logp >= 0 ? "+" : ""}${row.delta_logp.toFixed(3)}`;
        const verdict = row.passes_filter ? "通过" : "未通过";
        sections.push(
          `| ${role} | \`${row.smiles}\` | ${row.mw.toFixed(2)} | ${row.logp.toFixed(3)} | ${delta} | ${row.tpsa.toFixed(2)} | ${row.qed.toFixed(3)} | ${verdict} |`,
        );
      }
      sections.push("");
    }
  }

  if (input.chemistry.screeningSummary !== null) {
    const s = input.chemistry.screeningSummary;
    sections.push("---");
    sections.push("");
    sections.push("## 附录 C：候选分子筛选概览");
    sections.push("");
    sections.push(
      `- 总分子数：${s.totalCount} · 通过筛选：${s.passedCount} · PAINS 命中：${s.painsCount} · 非法 SMILES：${s.invalidCount}`,
    );
    if (input.chemistry.derivedDatasetIds.length > 0) {
      sections.push(
        `- 派生性质数据集：${input.chemistry.derivedDatasetIds.map((id) => `\`${id}\``).join("、")}`,
      );
    }
    sections.push("");
  }

  sections.push("---");
  sections.push("");
  sections.push(
    "> **免责声明（Research Use Only）**：本报告由 PharmaFlow 本地智能体基于公开文献/登记表/说明书及计算化学描述符生成，仅供早期药物研发与科研辅助参考，不构成临床诊疗、用药决策或监管申报依据。",
  );

  return sections.join("\n");
}
