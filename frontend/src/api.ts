import type {
  CockpitOverview,
  ConfigDiffResponse,
  ConfigDomain,
  ConfigRevision,
  ExportAuditRecord,
  MockTask1Delivery,
  StaffAccount,
  StaffTokenResponse,
  Task1ConfigSyncPayload,
} from "./types";

const API_BASE = "/api/v1";

export class ApiError extends Error {
  code: string;
  status: number;

  constructor(status: number, code: string, message: string) {
    super(message);
    this.status = status;
    this.code = code;
  }
}

async function requestJson<T>(
  path: string,
  options: RequestInit = {},
  token?: string
): Promise<{ data: T; headers: Headers }> {
  const headers = new Headers(options.headers || {});
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (options.body && !(options.body instanceof FormData) && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  const resp = await fetch(`${API_BASE}${path}`, {
    ...options,
    headers,
  });

  if (!resp.ok) {
    let code = "HTTP_ERROR";
    let message = `Request failed (${resp.status})`;
    try {
      const errBody = await resp.json();
      if (errBody && typeof errBody.code === "string") {
        code = errBody.code;
        message = errBody.message || message;
      }
    } catch {
      // keep fallback
    }
    throw new ApiError(resp.status, code, message);
  }

  const data = (await resp.json()) as T;
  return { data, headers: resp.headers };
}

export async function fetchDemoAccounts(): Promise<StaffAccount[]> {
  const { data } = await requestJson<StaffAccount[]>("/auth/demo-accounts");
  return data;
}

export async function loginStaff(userId: string): Promise<StaffTokenResponse> {
  const { data } = await requestJson<StaffTokenResponse>("/auth/staff/token", {
    method: "POST",
    body: JSON.stringify({ user_id: userId }),
  });
  return data;
}

export interface CockpitQueryParams {
  channel?: string;
  city?: string;
  station_id?: string;
  date_from?: string;
  date_to?: string;
  granularity?: "auto" | "hour" | "day";
}

export async function fetchCockpitOverview(
  token: string,
  params: CockpitQueryParams
): Promise<{ overview: CockpitOverview; zeroPiiHeader: string | null }> {
  const qs = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v) qs.set(k, v);
  });
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  const { data, headers } = await requestJson<CockpitOverview>(`/cockpit/overview${suffix}`, {}, token);
  return { overview: data, zeroPiiHeader: headers.get("X-Zero-PII-Verified") };
}

export async function fetchPublishedConfig(
  token: string,
  domain: ConfigDomain,
  scopeKey = "global"
): Promise<ConfigRevision> {
  const { data } = await requestJson<ConfigRevision>(
    `/config/${domain}/published?scope_key=${encodeURIComponent(scopeKey)}`,
    {},
    token
  );
  return data;
}

export async function fetchAllRevisions(
  token: string,
  domain?: ConfigDomain,
  status?: string
): Promise<ConfigRevision[]> {
  const qs = new URLSearchParams();
  if (domain) qs.set("domain", domain);
  if (status) qs.set("status", status);
  const suffix = qs.toString() ? `?${qs.toString()}` : "";
  const { data } = await requestJson<ConfigRevision[]>(`/config/revisions${suffix}`, {}, token);
  return data;
}

export async function createConfigDraft(
  token: string,
  domain: ConfigDomain,
  body: {
    scope_key: string;
    payload: Record<string, unknown>;
    change_summary: string;
    submit_immediately: boolean;
  }
): Promise<ConfigRevision> {
  const { data } = await requestJson<ConfigRevision>(
    `/config/${domain}/drafts`,
    {
      method: "POST",
      body: JSON.stringify(body),
    },
    token
  );
  return data;
}

export async function submitRevision(token: string, revisionId: string): Promise<ConfigRevision> {
  const { data } = await requestJson<ConfigRevision>(
    `/config/revisions/${revisionId}/submit`,
    { method: "POST" },
    token
  );
  return data;
}

export async function reviewRevision(
  token: string,
  revisionId: string,
  decision: "approve" | "reject",
  comment: string
): Promise<ConfigRevision> {
  const { data } = await requestJson<ConfigRevision>(
    `/config/revisions/${revisionId}/review`,
    {
      method: "POST",
      body: JSON.stringify({ decision, comment }),
    },
    token
  );
  return data;
}

export async function diffConfigVersions(
  token: string,
  domain: ConfigDomain,
  scopeKey: string,
  baseVersion: number,
  targetVersion: number
): Promise<ConfigDiffResponse> {
  const qs = new URLSearchParams({
    scope_key: scopeKey,
    base_version: String(baseVersion),
    target_version: String(targetVersion),
  });
  const { data } = await requestJson<ConfigDiffResponse>(`/config/${domain}/diff?${qs.toString()}`, {}, token);
  return data;
}

export async function rollbackConfig(
  token: string,
  domain: ConfigDomain,
  scopeKey: string,
  targetVersion: number,
  reason: string
): Promise<ConfigRevision> {
  const { data } = await requestJson<ConfigRevision>(
    `/config/${domain}/rollback`,
    {
      method: "POST",
      body: JSON.stringify({ scope_key: scopeKey, target_version: targetVersion, reason }),
    },
    token
  );
  return data;
}

export async function fetchTask1Export(token: string): Promise<Task1ConfigSyncPayload> {
  const { data } = await requestJson<Task1ConfigSyncPayload>("/config/export/task1", {}, token);
  return data;
}

export async function fetchMockTask1Deliveries(token: string): Promise<MockTask1Delivery[]> {
  const { data } = await requestJson<MockTask1Delivery[]>("/webhooks/mock-task1/deliveries", {}, token);
  return data;
}

export async function fetchExportRecords(token: string): Promise<ExportAuditRecord[]> {
  const { data } = await requestJson<ExportAuditRecord[]>("/exports/records", {}, token);
  return data;
}

export async function downloadWatermarkedExport(
  token: string,
  body: {
    format: "csv" | "xlsx";
    report_type: "full_cockpit" | "kpis" | "channels" | "stations" | "concurrency" | "qa_summary";
    channel?: string;
    city?: string;
    station_id?: string;
    date_from?: string;
    date_to?: string;
  }
): Promise<{ filename: string; auditId: string | null; sha256: string | null }> {
  const resp = await fetch(`${API_BASE}/exports/generate`, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${token}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify(body),
  });
  if (!resp.ok) {
    const err = await resp.json().catch(() => ({ code: "EXPORT_FAILED", message: "Export failed" }));
    throw new ApiError(resp.status, err.code || "EXPORT_FAILED", err.message || "Export failed");
  }
  const blob = await resp.blob();
  const disp = resp.headers.get("Content-Disposition") || "";
  const match = disp.match(/filename="([^"]+)"/);
  const filename = match ? match[1] : `cockpit_report.${body.format}`;
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  return {
    filename,
    auditId: resp.headers.get("X-Export-Audit-Id"),
    sha256: resp.headers.get("X-Export-SHA256"),
  };
}
