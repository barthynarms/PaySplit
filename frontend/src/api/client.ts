import { supabase } from "../lib/supabase";
import type {
  AccountInfo,
  AppNotification,
  Bank,
  Beneficiary,
  SplitPreview,
  SplitRule,
  SplitRuleItem,
  SplitRun,
  StatementData,
  TransactionDetail,
  TransactionItem,
  TransactionType,
  TransferRecord,
  UpcomingSplit,
  UserProfile,
} from "../types/api";

const API_URL = ((import.meta.env.VITE_API_URL as string | undefined)?.trim() || "http://127.0.0.1:8000").replace(
  /\/$/,
  ""
);

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function getAccessToken(): Promise<string | null> {
  if (!supabase) return null;
  const { data } = await supabase.auth.getSession();
  return data.session?.access_token ?? null;
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = await getAccessToken();
  const headers = new Headers(init.headers);
  if (token) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  if (init.body && !headers.has("Content-Type")) {
    headers.set("Content-Type", "application/json");
  }

  let resp: Response;
  try {
    resp = await fetch(`${API_URL}${path}`, { ...init, headers });
  } catch {
    throw new ApiError("Could not reach the PaySplit server. Check your connection.", 0);
  }

  const contentType = resp.headers.get("content-type") || "";
  if (!resp.ok) {
    let message = `Request failed (${resp.status})`;
    if (contentType.includes("application/json")) {
      const errBody = await resp.json().catch(() => null);
      if (errBody?.detail) {
        message = typeof errBody.detail === "string" ? errBody.detail : JSON.stringify(errBody.detail);
      }
    }
    throw new ApiError(message, resp.status);
  }

  if (contentType.includes("application/json")) {
    return (await resp.json()) as T;
  }
  return (await resp.text()) as unknown as T;
}

async function downloadFile(path: string, filename: string): Promise<void> {
  const token = await getAccessToken();
  const headers = new Headers();
  if (token) headers.set("Authorization", `Bearer ${token}`);
  const resp = await fetch(`${API_URL}${path}`, { headers });
  if (!resp.ok) {
    throw new ApiError(`Download failed (${resp.status})`, resp.status);
  }
  const blob = await resp.blob();
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = filename;
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
}

export const api = {
  getMe: () => request<UserProfile>("/me"),
  updateMe: (full_name: string) =>
    request<UserProfile>("/me", { method: "PATCH", body: JSON.stringify({ full_name }) }),

  verifyKyc: (payload: { id_type: "NIN" | "BVN"; id_number: string; selfie_image: string }) =>
    request<{ status: string; liveness_passed: boolean; face_match: boolean | null }>("/kyc/verify", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  getAccounts: () => request<{ accounts: AccountInfo[] }>("/accounts"),
  setupAccounts: (payload: { first_name: string; last_name: string; phone: string }) =>
    request<{ accounts: AccountInfo[] }>("/accounts/setup", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listBanks: () => request<{ banks: Bank[] }>("/banks"),
  resolveBankAccount: (payload: { bank_code: string; account_number: string }) =>
    request<{ account_number: string; account_name: string; bank_code: string }>("/banks/resolve", {
      method: "POST",
      body: JSON.stringify(payload),
    }),

  listBeneficiaries: () => request<{ beneficiaries: Beneficiary[] }>("/beneficiaries"),
  createBeneficiary: (payload: {
    name: string;
    bank_code: string;
    account_number: string;
    account_name?: string;
  }) => request<Beneficiary>("/beneficiaries", { method: "POST", body: JSON.stringify(payload) }),
  deleteBeneficiary: (id: string) =>
    request<{ status: string; id: string }>(`/beneficiaries/${id}`, { method: "DELETE" }),

  listSplitRules: () => request<{ split_rules: SplitRule[] }>("/split-rules"),
  createSplitRule: (payload: {
    name: string;
    cycle_day: number;
    active: boolean;
    items: Omit<SplitRuleItem, "id" | "beneficiary_name">[];
  }) => request<SplitRule>("/split-rules", { method: "POST", body: JSON.stringify(payload) }),
  updateSplitRule: (
    id: string,
    payload: {
      name?: string;
      cycle_day?: number;
      active?: boolean;
      items?: Omit<SplitRuleItem, "id" | "beneficiary_name">[];
    }
  ) => request<SplitRule>(`/split-rules/${id}`, { method: "PUT", body: JSON.stringify(payload) }),
  patchSplitRule: (id: string, payload: { active?: boolean; name?: string; cycle_day?: number }) =>
    request<SplitRule>(`/split-rules/${id}`, { method: "PATCH", body: JSON.stringify(payload) }),
  deleteSplitRule: (id: string) =>
    request<{ status: string; id: string }>(`/split-rules/${id}`, { method: "DELETE" }),
  previewSplitRule: (payload: {
    amount_kobo: number;
    rule_id?: string;
    items?: Omit<SplitRuleItem, "id" | "beneficiary_name">[];
  }) => request<SplitPreview>("/split-rules/preview", { method: "POST", body: JSON.stringify(payload) }),

  getUpcomingSplit: () => request<UpcomingSplit>("/splits/upcoming"),
  listSplitRuns: () => request<{ runs: SplitRun[] }>("/splits/runs"),
  getSplitRun: (id: string) => request<SplitRun>(`/splits/runs/${id}`),
  runSplitNow: (payload?: { cycle_key?: string; amount_kobo?: number }) =>
    request<SplitRun>("/splits/run", {
      method: "POST",
      body: payload ? JSON.stringify(payload) : undefined,
    }),
  retryTransfer: (transferId: string) =>
    request<TransferRecord>(`/transfers/${transferId}/retry`, { method: "POST" }),

  listTransactions: (params?: {
    type?: TransactionType | "";
    status?: string;
    from_date?: string;
    to_date?: string;
    limit?: number;
    offset?: number;
  }) => {
    const qs = new URLSearchParams();
    if (params?.type) qs.set("type", params.type);
    if (params?.status) qs.set("status", params.status);
    if (params?.from_date) qs.set("from_date", params.from_date);
    if (params?.to_date) qs.set("to_date", params.to_date);
    if (params?.limit) qs.set("limit", String(params.limit));
    if (params?.offset) qs.set("offset", String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<{ transactions: TransactionItem[]; total: number }>(`/transactions${suffix}`);
  },
  getTransactionDetail: (type: TransactionType, id: string) =>
    request<TransactionDetail>(`/transactions/${type}/${id}`),
  downloadReceipt: (type: TransactionType, id: string, format: "html" | "txt") =>
    downloadFile(`/transactions/${type}/${id}/receipt?format=${format}`, `paysplit-receipt-${id}.${format}`),

  getStatement: (from_date?: string, to_date?: string) => {
    const qs = new URLSearchParams();
    if (from_date) qs.set("from_date", from_date);
    if (to_date) qs.set("to_date", to_date);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return request<StatementData>(`/statements${suffix}`);
  },
  downloadStatementCsv: (from_date?: string, to_date?: string) => {
    const qs = new URLSearchParams();
    if (from_date) qs.set("from_date", from_date);
    if (to_date) qs.set("to_date", to_date);
    const suffix = qs.toString() ? `?${qs.toString()}` : "";
    return downloadFile(`/statements/export${suffix}`, `paysplit-statement.csv`);
  },

  listNotifications: () =>
    request<{ notifications: AppNotification[]; unread_count: number }>("/notifications"),
  markNotificationRead: (id: string) =>
    request<AppNotification>(`/notifications/${id}/read`, { method: "POST" }),
  markAllNotificationsRead: () =>
    request<{ status: string }>("/notifications/read-all", { method: "POST" }),
};
