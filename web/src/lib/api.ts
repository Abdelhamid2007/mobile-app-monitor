// Every call to the Python API: cookie session, CSRF token, and the client the owner is looking at.
let csrf = "";
export const setCsrf = (token: string) => { csrf = token; };

const ORG_KEY = "mam.org";
export const currentOrg = () => localStorage.getItem(ORG_KEY) || "";
export const setCurrentOrg = (id: string | number | null) =>
  id ? localStorage.setItem(ORG_KEY, String(id)) : localStorage.removeItem(ORG_KEY);

export class ApiError extends Error {
  constructor(public status: number, message: string) { super(message); }
}

export async function api<T = unknown>(path: string, options: { method?: string; body?: unknown; scoped?: boolean } = {}): Promise<T> {
  const url = new URL(path, window.location.origin);
  if (options.scoped && currentOrg()) url.searchParams.set("org", currentOrg());
  const res = await fetch(url.pathname + url.search, {
    method: options.method || "GET",
    credentials: "same-origin",
    headers: { "Content-Type": "application/json", ...(csrf ? { "X-CSRF-Token": csrf } : {}) },
    body: options.body === undefined ? undefined : JSON.stringify(options.body),
  });
  if (res.status === 204) return undefined as T;
  const data = await res.json().catch(() => ({}));
  if (!res.ok) throw new ApiError(res.status, data.error || `Erreur ${res.status}`);
  return data as T;
}

export const scoped = <T,>(path: string, method = "GET", body?: unknown) => api<T>(path, { method, body, scoped: true });

// Types of the API
export type Role = "owner" | "admin" | "member";
export interface Me { id: number; email: string; name: string; role: Role; csrf: string; org: { id: number; name: string; slug: string; plan: string } | null }
export interface Check { id: number; ts: number; ok: number; status: number | null; ms: number | null; error: string; ssl_days: number | null; steps?: Step[] | null }
export interface Step { name: string; ms: number; ok: boolean }
export interface Incident { id: number; monitor: string; started: number; ended: number | null; cause: string; monitor_name?: string; monitor_id?: number }
export interface Stats { checks: number; passed: number; uptime: number | null; avg_ms: number | null; p95_ms: number | null }
export type State = "up" | "down" | "degraded" | "paused" | "unknown";
export interface Monitor {
  id: number; name: string; type: "http" | "journey"; url: string; interval_minutes: number; timeout_seconds: number;
  keyword: string; expect_low: number; expect_high: number; ssl_warn_days: number; paused: number;
  state: State; last: Check | null; uptime: { "24h": number | null; "7d": number | null; "30d": number | null };
  stats_24h: Stats; incident: Incident | null;
  journey?: Journey | null; incidents?: Incident[]; recent?: Check[]; has_capture?: boolean;
}
export interface JourneyStep { name?: string; action: string; text?: string; role?: string; label?: string; placeholder?: string; selector?: string; value?: string; url?: string; key?: string; ms?: number; absent?: boolean; timeout_ms?: number }
export interface Journey { name?: string; url: string; device?: string; locale?: string; steps: JourneyStep[] }
export interface Series { points: { ts: number; ok: boolean; failed: number; ms: number | null; n: number }[]; days: { day: number; uptime: number | null; checks: number }[]; stats: Stats }
export interface Plan { label: string; monitors: number; journeys: number; min_interval: number; price_mad: number | null }
export interface Settings { name: string; plan: string; slug: string; failures_before_alert: number; email_to: string[]; whatsapp_to: string[]; status_page_public: boolean; channels: { email: boolean; whatsapp: boolean } }
export interface Member { id: number; email: string; name: string; role: Role; created: number; last_login: number | null }
