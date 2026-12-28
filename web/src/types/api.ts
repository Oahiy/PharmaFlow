/** TypeScript contracts mirroring api/schemas.py, workbench.py, datasets.py, and molecules.py. */

export type ThreadStatus = "idle" | "running" | "awaiting_approval" | "error";
export type DatasetKind = "builtin" | "uploaded" | "derived";
export type TaskKind = "lit" | "mol";
export type SourceType = "pubmed" | "trial" | "label";
export type Phase = "PHASE1" | "PHASE1_PHASE2" | "PHASE2" | "PHASE3" | "PHASE4";
export type Indication = "NSCLC" | "CRC" | "PDAC" | "SOLID_TUMORS" | "OTHER";
export type Severity =
  | "any_grade"
  | "grade_3_or_higher"
  | "grade_3_to_4"
  | "serious"
  | "non_serious";
export type Attribution = "treatment_related" | "all_cause";
export type Dimension =
  | "regimen"
  | "dose"
  | "trial"
  | "phase"
  | "indication"
  | "severity"
  | "attribution"
  | "sample_size";
export type DiscardReason =
  | "quote_not_found"
  | "number_not_in_quote"
  | "trial_not_found"
  | "dose_not_found"
  | "scope_not_verified"
  | "invalid_record"
  | "label_table_unparsed";
export type CriticIssueKind =
  | "missing_result"
  | "unverified_ids"
  | "missing_evidence"
  | "unexplained_conflict"
  | "trial_table_truncated";

export interface LipinskiThresholds {
  max_mw: number;
  max_logp: number;
  max_hbd: number;
  max_hba: number;
  max_violations: number;
}

export interface ScreeningTemplate {
  target: string;
  thresholds: LipinskiThresholds;
  search_terms: string[];
}

export interface TemplateRecord extends ScreeningTemplate {
  updated_at: string;
}

export interface TemplateListResponse {
  templates: TemplateRecord[];
}

export interface TemplateUpsertRequest {
  thresholds: LipinskiThresholds;
  search_terms: string[];
}

export interface ThreadSummary {
  thread_id: string;
  user_id: string;
  title: string;
  custom_title: boolean;
  status: ThreadStatus;
  dataset_id: string | null;
  created_at: string;
  updated_at: string;
}

export interface ThreadListResponse {
  threads: ThreadSummary[];
}

export interface ThreadCreated {
  thread_id: string;
}

export interface CreateThreadRequest {
  user_id?: string;
  title?: string;
}

export interface UpdateThreadRequest {
  user_id: string;
  title: string;
}

export interface ArtifactReference {
  artifact_id: string;
  filename: string;
  size_bytes: number;
  media_type: "image/png";
}

export interface ToolCallItem {
  id?: string | null;
  name: string;
  args: Record<string, unknown>;
}

export interface InvalidToolCallItem {
  id?: string | null;
  name?: string | null;
  args?: string | null;
  error?: string | null;
}

export interface HumanHistoryMessage {
  role: "human";
  content: string | Array<string | Record<string, unknown>>;
}

export interface AIHistoryMessage {
  role: "ai";
  content: string | Array<string | Record<string, unknown>>;
  tool_calls: ToolCallItem[];
  invalid_tool_calls: InvalidToolCallItem[];
}

export interface ToolHistoryMessage {
  role: "tool";
  content: string | Array<string | Record<string, unknown>>;
  name: string | null;
  tool_call_id: string;
  status: "success" | "error";
  files?: ArtifactReference[];
}

export type HistoryMessage =
  | HumanHistoryMessage
  | AIHistoryMessage
  | ToolHistoryMessage;

export interface Subtask {
  id: string;
  kind: TaskKind;
  goal: string;
  tools: string[];
}

export interface AEQuery {
  drugs: string[];
  terms: string[];
  indication: Indication | null;
  phase: Phase | null;
  severity: Severity | null;
  attribution: Attribution | null;
}

export interface PlanSummary {
  tasks: Subtask[];
  ae_query: AEQuery | null;
  recalled_template: ScreeningTemplate | null;
}

export interface CriticIssueSummary {
  subtask_id: string;
  kind: CriticIssueKind;
  ids: string[];
  detail: string;
}

export interface AEEvidenceItem {
  evidence_id: string;
  drug: string;
  combination_with: string[];
  source_type: SourceType;
  source_id: string;
  trial_id: string | null;
  trial_name: string | null;
  phase: Phase | null;
  indication: Indication | null;
  arm: string;
  dose: string | null;
  sample_size: number | null;
  term: string | null;
  severity: Severity;
  attribution: Attribution | null;
  affected: number | null;
  percent: number | null;
  quote: string;
  rate: number;
  interval_95: [number, number] | null;
}

export interface PairFinding {
  drug: string;
  term_key: string | null;
  left_id: string;
  right_id: string;
  reasons: Dimension[];
  intervals_overlap: boolean | null;
  verdict: "consistent" | "conflict" | "not_comparable";
}

export interface NearMiss {
  evidence_id: string;
  reasons: Dimension[];
}

export interface EvidenceGap {
  drug: string;
  term_key: string | null;
  near_misses: NearMiss[];
}

export interface TrialTableCoverage {
  nct_id: string;
  term: string;
  category: "serious" | "other";
  drugs: string[];
  returned_count: number;
  matched_count: number;
}

export interface DiscardedExtraction {
  source_id: string;
  reason: DiscardReason;
  detail: string;
}

export interface AEComparisonPayload {
  query: AEQuery;
  records: AEEvidenceItem[];
  matching_ids: string[];
  pairs: PairFinding[];
  gaps: EvidenceGap[];
  head_to_head_trials: string[];
  incomplete_trial_tables: TrialTableCoverage[];
  discarded: DiscardedExtraction[];
}

export interface MoleculeProperties {
  smiles: string;
  molecule_chembl_id: string | null;
  mw: number;
  logp: number;
  hbd: number;
  hba: number;
  tpsa: number;
  qed: number;
}

export interface DruglikeMolecule {
  smiles: string;
  molecule_chembl_id: string | null;
  lipinski_violations: Array<"mw" | "logp" | "hbd" | "hba">;
  passes_lipinski: boolean;
  pains_alerts: string[];
  passes_filter: boolean;
}

export interface ProposedAnalog extends MoleculeProperties {
  rule_id: string;
  rule_description: string;
  delta_logp: number;
  pains_alerts: string[];
  recommended: boolean;
}

export interface ApprovalInterrupt {
  parent: MoleculeProperties;
  analogs: ProposedAnalog[];
  rationale: string | null;
  suggested_template: ScreeningTemplate;
  validation_error: string | null;
}

export interface PendingApproval {
  interrupt_id: string;
  proposal: ApprovalInterrupt;
}

export interface ApprovedAnalog extends MoleculeProperties, DruglikeMolecule {
  delta_logp: number;
  edited: boolean;
}

export interface AnalogComparison {
  parent: MoleculeProperties;
  approved: ApprovedAnalog[];
  thresholds: LipinskiThresholds;
}

export interface ThreadState {
  thread_id: string;
  exists: boolean;
  next_nodes: string[];
  step_count: number;
  messages: HistoryMessage[];
  incomplete_turn?: boolean;
  pending_approval?: PendingApproval;
  plan?: PlanSummary;
  ae_comparison?: AEComparisonPayload;
  analog_comparisons?: AnalogComparison[];
  issues?: CriticIssueSummary[];
}

export interface RunRequest {
  message: string;
  max_steps?: number;
  dataset_id?: string | null;
  user_id: string;
}

export interface ApprovalDecision {
  approved_smiles: string[];
  save_template: boolean;
  template: ScreeningTemplate | null;
}

export interface ResumeRequest {
  user_id: string;
  decision: ApprovalDecision;
}

export interface UploadedDataset {
  dataset_id: string;
  filename: string;
  row_count: number;
  columns: string[];
}

export interface DatasetSummary {
  dataset_id: string;
  kind: DatasetKind;
  filename: string;
  row_count: number;
  columns: string[];
  size_bytes: number;
  updated_at: string;
}

export interface DatasetListResponse {
  datasets: DatasetSummary[];
}

export interface DatasetPreview {
  dataset_id: string;
  kind: DatasetKind;
  columns: string[];
  total_rows: number;
  offset: number;
  limit: number;
  rows: Array<Record<string, string>>;
}

export interface MoleculePreviewRequest {
  smiles: string;
  reference_smiles?: string | null;
  thresholds?: LipinskiThresholds;
  width?: number;
  height?: number;
}

export interface MoleculePreview {
  valid: boolean;
  error: string | null;
  canonical_smiles: string | null;
  svg: string | null;
  properties: MoleculeProperties | null;
  delta_logp: number | null;
  screening: DruglikeMolecule | null;
  highlighted_atoms: number[];
}

export interface BatchSvgRequest {
  smiles: string[];
  reference_smiles?: string | null;
  width?: number;
  height?: number;
}

export interface MoleculeSvgItem {
  smiles: string;
  valid: boolean;
  canonical_smiles: string | null;
  svg: string | null;
  highlighted_atoms: number[];
}

export interface BatchSvgResponse {
  items: MoleculeSvgItem[];
}

/** Server-Sent Event payloads streamed by POST /runs and /resume. */
export interface NodeEventData {
  node: string;
  subtask_id?: string;
  recovering?: boolean;
}

export interface PlanEventData {
  tasks: Subtask[];
  ae_query: AEQuery | null;
  recalled_template: ScreeningTemplate | null;
}

export interface CriticEventData {
  node: "Critic" | "ReviewAEEvidence";
  passed: boolean;
  critique_passes: number;
  will_retry: boolean;
  issues: CriticIssueSummary[];
  ae_comparison: AEComparisonPayload | null;
}

export interface ToolCallEventData {
  subtask_id?: string;
  tool_name: string | null;
  tool_call_id: string;
  args?: Record<string, unknown>;
  raw_args?: string | null;
}

export interface ToolResultEventData {
  subtask_id?: string;
  tool_name: string | null;
  tool_call_id: string;
  output: string;
  status: "success" | "error";
  files?: ArtifactReference[];
}

export interface TokenEventData {
  content: string;
}

export interface ErrorEventData {
  detail: string;
}

export interface InterruptEventData extends PendingApproval {
  thread_id: string;
}

export interface DoneEventData {
  thread_id: string;
  final_response: string;
}

export type WorkbenchSSEEvent =
  | { event: "node"; data: NodeEventData }
  | { event: "plan"; data: PlanEventData }
  | { event: "critic"; data: CriticEventData }
  | { event: "tool_call"; data: ToolCallEventData }
  | { event: "tool_result"; data: ToolResultEventData }
  | { event: "token"; data: TokenEventData }
  | { event: "interrupt"; data: InterruptEventData }
  | { event: "done"; data: DoneEventData }
  | { event: "error"; data: ErrorEventData };
