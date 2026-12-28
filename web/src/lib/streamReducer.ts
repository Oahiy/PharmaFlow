import type {
  AEComparisonPayload,
  ArtifactReference,
  CriticEventData,
  HistoryMessage,
  PendingApproval,
  PlanEventData,
  WorkbenchSSEEvent,
} from "../types/api.ts";

export interface LiveToolExecution {
  toolCallId: string;
  toolName: string;
  subtaskId: string | null;
  args?: Record<string, unknown>;
  rawArgs?: string | null;
  status: "running" | "success" | "error";
  output?: string;
  files?: ArtifactReference[];
}

export interface LiveBranchState {
  subtaskId: string;
  kind: "lit" | "mol" | "unknown";
  goal: string | null;
  activeNode: string;
  status: "running" | "done" | "awaiting_approval";
  nodes: string[];
  tools: LiveToolExecution[];
}

export interface LiveRunState {
  phase:
    | "idle"
    | "running"
    | "awaiting_approval"
    | "done"
    | "error"
    | "cancelled";
  userMessage: string | null;
  datasetId: string | null;
  activeNode: string | null;
  recovering: boolean;
  topLevelNodes: string[];
  plan: PlanEventData | null;
  branches: Record<string, LiveBranchState>;
  branchOrder: string[];
  standaloneTools: LiveToolExecution[];
  critiques: CriticEventData[];
  aeComparison: AEComparisonPayload | null;
  streamedText: string;
  finalResponse: string | null;
  pendingApproval: PendingApproval | null;
  errorDetail: string | null;
}

export function createInitialLiveRun(
  userMessage: string | null = null,
  datasetId: string | null = null,
): LiveRunState {
  return {
    phase: userMessage === null ? "idle" : "running",
    userMessage,
    datasetId,
    activeNode: null,
    recovering: false,
    topLevelNodes: [],
    plan: null,
    branches: {},
    branchOrder: [],
    standaloneTools: [],
    critiques: [],
    aeComparison: null,
    streamedText: "",
    finalResponse: null,
    pendingApproval: null,
    errorDetail: null,
  };
}

function ensureBranch(
  state: LiveRunState,
  subtaskId: string,
  nodeName: string,
): {
  branches: Record<string, LiveBranchState>;
  branchOrder: string[];
  branch: LiveBranchState;
} {
  const existing = state.branches[subtaskId];
  if (existing) {
    return {
      branches: state.branches,
      branchOrder: state.branchOrder,
      branch: existing,
    };
  }
  const planned = state.plan?.tasks.find((item) => item.id === subtaskId);
  const inferredKind =
    planned?.kind ??
    (nodeName === "LitResearcher"
      ? "lit"
      : nodeName === "MolAnalyst"
        ? "mol"
        : "unknown");
  const branch: LiveBranchState = {
    subtaskId,
    kind: inferredKind,
    goal: planned?.goal ?? null,
    activeNode: nodeName,
    status: "running",
    nodes: [],
    tools: [],
  };
  return {
    branches: { ...state.branches, [subtaskId]: branch },
    branchOrder: [...state.branchOrder, subtaskId],
    branch,
  };
}

function upsertToolCall(
  list: LiveToolExecution[],
  next: LiveToolExecution,
): LiveToolExecution[] {
  const index = list.findIndex((item) => item.toolCallId === next.toolCallId);
  if (index === -1) {
    return [...list, next];
  }
  const copy = [...list];
  copy[index] = { ...copy[index], ...next };
  return copy;
}

function applyToolResult(
  list: LiveToolExecution[],
  event: Extract<WorkbenchSSEEvent, { event: "tool_result" }>["data"],
): LiveToolExecution[] {
  const index = list.findIndex(
    (item) => item.toolCallId === event.tool_call_id,
  );
  const updated: LiveToolExecution =
    index === -1
      ? {
          toolCallId: event.tool_call_id,
          toolName: event.tool_name ?? "unknown",
          subtaskId: event.subtask_id ?? null,
          status: event.status,
          output: event.output,
          files: event.files,
        }
      : {
          ...list[index],
          toolName: event.tool_name ?? list[index].toolName,
          status: event.status,
          output: event.output,
          files: event.files,
        };
  if (index === -1) {
    return [...list, updated];
  }
  const copy = [...list];
  copy[index] = updated;
  return copy;
}

export function reduceLiveRun(
  state: LiveRunState,
  incoming: WorkbenchSSEEvent,
): LiveRunState {
  switch (incoming.event) {
    case "node": {
      const { node, subtask_id: subtaskId, recovering } = incoming.data;
      if (subtaskId) {
        const ensured = ensureBranch(state, subtaskId, node);
        const branch: LiveBranchState = {
          ...ensured.branch,
          activeNode: node,
          status:
            node === "approve_analogs"
              ? "awaiting_approval"
              : node === "finalize"
                ? "done"
                : "running",
          nodes: [...ensured.branch.nodes, node],
        };
        return {
          ...state,
          phase: "running",
          activeNode: `${node} · ${subtaskId}`,
          recovering: Boolean(recovering),
          branches: { ...ensured.branches, [subtaskId]: branch },
          branchOrder: ensured.branchOrder,
        };
      }
      return {
        ...state,
        phase: "running",
        activeNode: node,
        recovering: Boolean(recovering),
        topLevelNodes: [...state.topLevelNodes, node],
      };
    }

    case "plan": {
      const branches = { ...state.branches };
      const branchOrder = [...state.branchOrder];
      for (const task of incoming.data.tasks) {
        if (!branches[task.id]) {
          branches[task.id] = {
            subtaskId: task.id,
            kind: task.kind,
            goal: task.goal,
            activeNode: task.kind === "lit" ? "LitResearcher" : "MolAnalyst",
            status: "running",
            nodes: [],
            tools: [],
          };
          branchOrder.push(task.id);
        }
      }
      return {
        ...state,
        plan: incoming.data,
        branches,
        branchOrder,
      };
    }

    case "tool_call": {
      const entry: LiveToolExecution = {
        toolCallId: incoming.data.tool_call_id,
        toolName: incoming.data.tool_name ?? "unknown",
        subtaskId: incoming.data.subtask_id ?? null,
        args: incoming.data.args,
        rawArgs: incoming.data.raw_args,
        status: "running",
      };
      if (incoming.data.subtask_id) {
        const ensured = ensureBranch(state, incoming.data.subtask_id, "tools");
        const branch: LiveBranchState = {
          ...ensured.branch,
          tools: upsertToolCall(ensured.branch.tools, entry),
        };
        return {
          ...state,
          branches: { ...ensured.branches, [incoming.data.subtask_id]: branch },
          branchOrder: ensured.branchOrder,
        };
      }
      return {
        ...state,
        standaloneTools: upsertToolCall(state.standaloneTools, entry),
      };
    }

    case "tool_result": {
      if (incoming.data.subtask_id) {
        const ensured = ensureBranch(state, incoming.data.subtask_id, "tools");
        const branch: LiveBranchState = {
          ...ensured.branch,
          tools: applyToolResult(ensured.branch.tools, incoming.data),
        };
        return {
          ...state,
          branches: { ...ensured.branches, [incoming.data.subtask_id]: branch },
          branchOrder: ensured.branchOrder,
        };
      }
      return {
        ...state,
        standaloneTools: applyToolResult(state.standaloneTools, incoming.data),
      };
    }

    case "critic": {
      return {
        ...state,
        critiques: [...state.critiques, incoming.data],
        aeComparison: incoming.data.ae_comparison ?? state.aeComparison,
      };
    }

    case "token": {
      return {
        ...state,
        streamedText: state.streamedText + incoming.data.content,
      };
    }

    case "interrupt": {
      return {
        ...state,
        phase: "awaiting_approval",
        activeNode: "等待分子改造审批",
        pendingApproval: {
          interrupt_id: incoming.data.interrupt_id,
          proposal: incoming.data.proposal,
        },
      };
    }

    case "done": {
      return {
        ...state,
        phase: "done",
        activeNode: null,
        finalResponse: incoming.data.final_response,
        pendingApproval: null,
      };
    }

    case "error": {
      return {
        ...state,
        phase: "error",
        errorDetail: incoming.data.detail,
      };
    }
  }
}

/**
 * When the user switches away from a running thread and switches back, the
 * checkpoint snapshot may already include the in-flight turn's HumanMessage
 * (and partial tool messages). Strip that incomplete trailing turn while the
 * live SSE stream is rendering it to prevent duplicate messages.
 */
export function filterHistoryDuringLiveRun(
  messages: HistoryMessage[],
  incompleteTurn: boolean,
  liveRun: LiveRunState | null,
): HistoryMessage[] {
  if (
    liveRun === null ||
    liveRun.userMessage === null ||
    !incompleteTurn ||
    (liveRun.phase !== "running" && liveRun.phase !== "awaiting_approval")
  ) {
    return messages;
  }
  for (let index = messages.length - 1; index >= 0; index -= 1) {
    if (messages[index].role === "human") {
      return messages.slice(0, index);
    }
  }
  return messages;
}
