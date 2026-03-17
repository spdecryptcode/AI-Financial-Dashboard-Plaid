/**
 * API client — all fetch helpers and TanStack Query hooks.
 * Base URL is read from NEXT_PUBLIC_API_URL (defaults to localhost:8000).
 */
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";

// ── Response types ──────────────────────────────────────────────────────────

export interface NetWorthResponse {
  net_worth: number;
  total_assets: number;
  total_liabilities: number;
}

export interface SpendingSummaryResponse {
  total_amount: number;
  by_category: Record<string, number>;
}

export interface AnnualSpendingMonth {
  month: number;
  month_name: string;
  total_amount: number;
  by_category: Record<string, number>;
}

export interface AnnualSpendingResponse {
  year: number;
  total_amount: number;
  by_category: Record<string, number>;
  months: AnnualSpendingMonth[];
}

export interface AccountSpending {
  account_id: string;
  account_name: string;
  official_name: string | null;
  account_type: string;
  total_amount: number;
  by_category: Record<string, number>;
}

export interface AlertItem {
  id: string;
  alert_type: string;
  severity: string;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface Position {
  ticker_symbol: string;
  quantity: number;
  current_price: number;
  market_value: number;
  unrealized_gain_loss: number;
  asset_class: string;
}

export interface PortfolioResponse {
  positions: Position[];
  total_value: number;
}

export interface AllocationSlice {
  asset_class: string;
  actual_pct: number;
  target_pct: number;
  drift_pct: number;
}

export interface MonteCarloPoint {
  year: number;
  p10: number;
  p25: number;
  p50: number;
  p75: number;
  p90: number;
}

export interface RetirementProjectionResponse {
  monte_carlo: MonteCarloPoint[];
  deterministic: number;
  years_to_retirement: number;
}

export interface Scenario {
  id: string;
  name: string;
  monthly_contribution_delta: number;
  retirement_age_delta: number;
  expected_return_override: number | null;
  median_outcome: number | null;
}

const BASE = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!res.ok) {
    const detail = await res.json().catch(() => ({ detail: res.statusText }));
    throw new Error(detail.detail ?? res.statusText);
  }
  return res.json() as Promise<T>;
}

// ── Net worth ──────────────────────────────────────────────────────────────

export function useNetWorth() {
  return useQuery({ queryKey: ["net-worth"], queryFn: () => apiFetch<NetWorthResponse>("/api/net-worth") });
}

export function useNetWorthHistory(days = 90) {
  return useQuery({
    queryKey: ["net-worth-history", days],
    queryFn: () => apiFetch(`/api/net-worth/history?days=${days}`),
  });
}

// ── Spending ────────────────────────────────────────────────────────────────

export function useSpendingSummary(year: number, month: number) {
  return useQuery({
    queryKey: ["spending-summary", year, month],
    queryFn: () => apiFetch<SpendingSummaryResponse>(`/api/spending/summary?year=${year}&month=${month}`),
  });
}

export function useSpendingTrends(year?: number, month?: number) {
  const qs = year && month ? `?year=${year}&month=${month}` : "";
  return useQuery({
    queryKey: ["spending-trends", year, month],
    queryFn: () => apiFetch(`/api/spending/trends${qs}`),
  });
}

export function useAnnualSpending(year: number) {
  return useQuery({
    queryKey: ["annual-spending", year],
    queryFn: () => apiFetch<AnnualSpendingResponse>(`/api/spending/annual?year=${year}`),
  });
}

export function useSpendingByAccount(year: number, month?: number) {
  const qs = month ? `?year=${year}&month=${month}` : `?year=${year}`;
  return useQuery({
    queryKey: ["spending-by-account", year, month],
    queryFn: () => apiFetch<AccountSpending[]>(`/api/spending/by-account${qs}`),
  });
}

// ── Transactions ────────────────────────────────────────────────────────────

export function useTransactions(params?: {
  start?: string;
  end?: string;
  category?: string;
  page?: number;
}) {
  const qs = new URLSearchParams();
  if (params?.start) qs.set("start", params.start);
  if (params?.end) qs.set("end", params.end);
  if (params?.category) qs.set("category", params.category);
  if (params?.page) qs.set("page", String(params.page));
  return useQuery({
    queryKey: ["transactions", params],
    queryFn: () => apiFetch(`/api/transactions?${qs}`),
  });
}

// ── Investments ──────────────────────────────────────────────────────────────

export function usePortfolio() {
  return useQuery({ queryKey: ["portfolio"], queryFn: () => apiFetch<PortfolioResponse>("/api/portfolio") });
}

export function useInvestmentAllocation() {
  return useQuery({
    queryKey: ["investment-allocation"],
    queryFn: () => apiFetch<AllocationSlice[]>("/api/investment-allocation"),
  });
}

// ── Retirement ──────────────────────────────────────────────────────────────

export function useRetirementProjection() {
  return useQuery({
    queryKey: ["retirement-projection"],
    queryFn: () => apiFetch<RetirementProjectionResponse>("/api/retirement/projection"),
  });
}

export function useScenarios() {
  return useQuery({ queryKey: ["scenarios"], queryFn: () => apiFetch<Scenario[]>("/api/scenarios") });
}

export function useCreateScenario() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      name: string;
      monthly_contribution_delta: number;
      retirement_age_delta: number;
      expected_return_override?: number;
    }) =>
      apiFetch<Scenario>("/api/scenarios", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["scenarios"] }),
  });
}

// ── Alerts ──────────────────────────────────────────────────────────────────

export function useAlerts() {
  return useQuery({ queryKey: ["alerts"], queryFn: () => apiFetch<AlertItem[]>("/api/alerts") });
}

export function useMarkAlertRead() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiFetch(`/api/alerts/${id}/read`, { method: "POST" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["alerts"] }),
  });
}

// ── Insights ────────────────────────────────────────────────────────────────

export function useInsights() {
  return useQuery({ queryKey: ["insights"], queryFn: () => apiFetch("/api/insights") });
}

// ── Plaid ───────────────────────────────────────────────────────────────────

export function usePlaidConnections() {
  return useQuery({
    queryKey: ["plaid-connections"],
    queryFn: () => apiFetch<{ id: string; institution_name: string; last_synced_at: string }[]>(
      "/api/plaid/connections"
    ),
  });
}

export function useCreateLinkToken() {
  return useMutation({
    mutationFn: () => apiFetch<{ link_token: string }>("/api/plaid/link-token", { method: "POST" }),
  });
}

export function useExchangeToken() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (body: {
      public_token: string;
      institution_id: string;
      institution_name: string;
    }) =>
      apiFetch("/api/plaid/exchange-token", { method: "POST", body: JSON.stringify(body) }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["plaid-connections"] });
      qc.invalidateQueries({ queryKey: ["net-worth"] });
    },
  });
}

export function useDeleteConnection() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => apiFetch(`/api/plaid/connections/${id}`, { method: "DELETE" }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["plaid-connections"] }),
  });
}

// ── Sync ────────────────────────────────────────────────────────────────────

export function useTriggerSync() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: () => apiFetch("/api/sync", { method: "POST" }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["net-worth"] });
      qc.invalidateQueries({ queryKey: ["transactions"] });
    },
  });
}

// ── Chat SSE ────────────────────────────────────────────────────────────────

/**
 * Opens an SSE stream to POST /api/chat.
 * onToken is called for each streamed token.
 * onDone is called when streaming ends.
 */
export async function streamChat(
  message: string,
  threadId: string,
  onToken: (token: string) => void,
  onDone: () => void,
  onError: (err: string) => void
): Promise<void> {
  const res = await fetch(`${BASE}/api/chat`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ message, thread_id: threadId }),
  });

  if (!res.ok || !res.body) {
    onError(`HTTP ${res.status}`);
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder();

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;

    const chunk = decoder.decode(value, { stream: true });
    for (const line of chunk.split("\n")) {
      if (!line.startsWith("data: ")) continue;
      try {
        const event = JSON.parse(line.slice(6));
        if (event.type === "token") onToken(event.content);
        else if (event.type === "done") { onDone(); return; }
        else if (event.type === "error") { onError(event.content); return; }
      } catch {
        // ignore malformed SSE lines
      }
    }
  }
  onDone();
}
