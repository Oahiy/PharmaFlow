import type {
  BatchSvgRequest,
  BatchSvgResponse,
  CreateThreadRequest,
  DatasetListResponse,
  DatasetPreview,
  MoleculePreview,
  MoleculePreviewRequest,
  TemplateListResponse,
  TemplateRecord,
  TemplateUpsertRequest,
  ThreadCreated,
  ThreadListResponse,
  ThreadState,
  ThreadSummary,
  UpdateThreadRequest,
  UploadedDataset,
} from "../types/api.ts";

export interface ValidationIssue {
  loc: Array<string | number>;
  msg: string;
}

export class ApiError extends Error {
  status: number;
  validationIssues: ValidationIssue[];

  constructor(
    status: number,
    message: string,
    validationIssues: ValidationIssue[] = [],
  ) {
    super(message);
    this.name = "ApiError";
    this.status = status;
    this.validationIssues = validationIssues;
  }
}

export async function parseApiError(response: Response): Promise<ApiError> {
  const text = await response.text();
  if (!text) {
    return new ApiError(response.status, `请求失败（HTTP ${response.status}）`);
  }
  try {
    const body = JSON.parse(text) as { detail?: unknown };
    if (typeof body.detail === "string") {
      return new ApiError(response.status, body.detail);
    }
    if (Array.isArray(body.detail)) {
      const issues = body.detail.map((entry) => {
        const item = entry as { loc?: Array<string | number>; msg?: string };
        return {
          loc: Array.isArray(item.loc) ? item.loc : [],
          msg: typeof item.msg === "string" ? item.msg : JSON.stringify(entry),
        };
      });
      const summary = issues
        .map((issue) =>
          issue.loc.length > 0
            ? `${issue.loc.slice(1).join(".")}: ${issue.msg}`
            : issue.msg,
        )
        .join("；");
      return new ApiError(response.status, summary || text, issues);
    }
  } catch {
    // Non-JSON error body; surface raw text directly.
  }
  return new ApiError(response.status, `${response.status} · ${text}`);
}

async function requestJson<T>(url: string, init?: RequestInit): Promise<T> {
  const response = await fetch(url, init);
  if (!response.ok) {
    throw await parseApiError(response);
  }
  return (await response.json()) as T;
}

async function requestNoContent(url: string, init?: RequestInit): Promise<void> {
  const response = await fetch(url, init);
  if (!response.ok) {
    throw await parseApiError(response);
  }
}

export const api = {
  health(): Promise<{ status: string }> {
    return requestJson("/health");
  },

  listThreads(userId: string, limit = 100): Promise<ThreadListResponse> {
    const params = new URLSearchParams({ user_id: userId, limit: String(limit) });
    return requestJson(`/api/threads?${params.toString()}`);
  },

  createThread(body: CreateThreadRequest): Promise<ThreadCreated> {
    return requestJson("/api/threads", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  },

  getThread(threadId: string): Promise<ThreadState> {
    return requestJson(`/api/threads/${encodeURIComponent(threadId)}`);
  },

  renameThread(
    threadId: string,
    body: UpdateThreadRequest,
  ): Promise<ThreadSummary> {
    return requestJson(`/api/threads/${encodeURIComponent(threadId)}`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  },

  deleteThread(threadId: string, userId: string): Promise<void> {
    const params = new URLSearchParams({ user_id: userId });
    return requestNoContent(
      `/api/threads/${encodeURIComponent(threadId)}?${params.toString()}`,
      { method: "DELETE" },
    );
  },

  listTemplates(userId: string): Promise<TemplateListResponse> {
    return requestJson(`/api/users/${encodeURIComponent(userId)}/templates`);
  },

  upsertTemplate(
    userId: string,
    target: string,
    body: TemplateUpsertRequest,
  ): Promise<TemplateRecord> {
    return requestJson(
      `/api/users/${encodeURIComponent(userId)}/templates/${encodeURIComponent(target)}`,
      {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(body),
      },
    );
  },

  deleteTemplate(userId: string, target: string): Promise<void> {
    return requestNoContent(
      `/api/users/${encodeURIComponent(userId)}/templates/${encodeURIComponent(target)}`,
      { method: "DELETE" },
    );
  },

  listDatasets(limit = 50): Promise<DatasetListResponse> {
    return requestJson(`/api/datasets?limit=${limit}`);
  },

  previewDataset(
    datasetId: string,
    limit = 20,
    offset = 0,
  ): Promise<DatasetPreview> {
    const params = new URLSearchParams({
      limit: String(limit),
      offset: String(offset),
    });
    return requestJson(
      `/api/datasets/${encodeURIComponent(datasetId)}/preview?${params.toString()}`,
    );
  },

  datasetDownloadUrl(datasetId: string): string {
    return `/api/datasets/${encodeURIComponent(datasetId)}/download`;
  },

  artifactUrl(threadId: string, artifactId: string): string {
    return `/api/threads/${encodeURIComponent(threadId)}/artifacts/${encodeURIComponent(artifactId)}`;
  },

  uploadDataset(file: File): Promise<UploadedDataset> {
    const form = new FormData();
    form.append("file", file, file.name);
    return requestJson("/api/datasets/upload", {
      method: "POST",
      body: form,
    });
  },

  previewMolecule(body: MoleculePreviewRequest): Promise<MoleculePreview> {
    return requestJson("/api/molecules/preview", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  },

  batchSvg(body: BatchSvgRequest): Promise<BatchSvgResponse> {
    return requestJson("/api/molecules/batch-svg", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  },
};
