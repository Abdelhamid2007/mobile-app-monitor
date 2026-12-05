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
export type Role = "owner" | "operator" | "admin" | "member";
export const isStaff = (role?: Role) => role === "owner" || role === "operator";
export const canEdit = (role?: Role) => role !== "member";
export interface Me { id: number; email: string; name: string; role: Role; csrf: string; password_login: boolean; passkeys: number; org: { id: number; name: string; slug: string; plan: string } | null }
export interface Check { id: number; ts: number; ok: number; status: number | null; ms: number | null; error: string; ssl_days: number | null; steps?: Step[] | null }
export interface Step { name: string; ms: number; ok: boolean; value?: string; shot?: string | null }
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
export interface JourneyStep { name?: string; action: string; text?: string; role?: string; label?: string; placeholder?: string; selector?: string; value?: string; url?: string; key?: string; ms?: number; absent?: boolean; timeout_ms?: number; code?: string }
export interface Journey { name?: string; url: string; device?: string; locale?: string; steps: JourneyStep[] }
export interface Series { points: { ts: number; ok: boolean; failed: number; ms: number | null; n: number }[]; days: { day: number; uptime: number | null; checks: number }[]; stats: Stats }
export interface Plan { label: string; monitors: number; journeys: number; min_interval: number; price_mad: number | null }
export interface Settings { name: string; plan: string; slug: string; failures_before_alert: number; email_to: string[]; whatsapp_to: string[]; status_page_public: boolean; channels: { email: boolean; whatsapp: boolean } }
export interface Member { id: number; email: string; name: string; role: Role; created: number; last_login: number | null; passkeys?: number; password_login?: number; certs?: number }
export interface Passkey { id: number; name: string; created: number; last_used: number | null; transports: string; alg: number }
export interface ClientCert { id: number; user_id: number; email: string; fingerprint: string; serial: string; subject: string; name: string; not_after: number | null; created: number; revoked: number | null }
export interface CertList { certs: ClientCert[]; required: boolean; header: string; presented: string | null; presented_known: boolean }
export interface NewCert { id: number; fingerprint: string; certificate: string; not_after: number; p12?: string }
export interface Device { name: string; kind: "phone" | "tablet" | "desktop"; os: string }
export interface PlayResult { ok: boolean; ms: number | null; error: string; steps: Step[]; device?: string; viewport?: { width: number; height: number }; shots?: (string | null)[] }
export type Severity = "blocker" | "major" | "minor" | "cosmetic";
export interface Issue { title: string; severity: Severity; screen: string; screens: string[] }
export interface PersonaResult { persona: string; artifact: string; platform: "android" | "ios" | "web" | null; device: string | null; locale: string | null; goal: string | null; score: number | null; issues: Issue[]; screens: string[]; videos: string[]; report: boolean }
export interface RunSummary { run_id: number; title: string; created: number | null; status: string | null; conclusion: string | null; url: string | null; org_id: number | null; org: string | null; collected: number | null; personas: number; score: number | null; issues: Record<Severity, number> }
export interface JobStep { name: string; status: string; conclusion: string | null; number: number; started: string | null; completed: string | null }
export interface Job { id: number; name: string; status: string; conclusion: string | null; started: string | null; completed: string | null; url: string; runner: string | null; labels: string[]; steps: JobStep[] }
export interface GhRun { id: number; status: string; conclusion: string | null; created: string; updated?: string; url: string; title: string; event?: string; actor?: string; jobs?: Job[] }
export interface CampaignInputs { android_personas: string; ios_personas: string; web_personas: string; web_url: string; brief: string; source_repo: string; app_id: string }
export interface Schedule { id: number; org_id: number | null; org: string | null; name: string; inputs: CampaignInputs; cadence: "daily" | "weekdays" | "weekly"; hour: number; minute: number; weekday: number; active: boolean; next_run: number | null; last_run: number | null; last_error: string }
export interface OrgStats {
  days: number;
  totals: { checks: number; failed: number; uptime: number | null; avg_ms: number | null; p95_ms: number | null; incidents: number; downtime_s: number; mttr_s: number | null };
  daily: { day: number; checks: number; failed: number; uptime: number | null; avg_ms: number | null; p95_ms: number | null; incidents: number; downtime_s: number }[];
  monitors: { id: number; name: string; type: string; checks: number; failed: number; uptime: number | null; avg_ms: number | null; p95_ms: number | null; incidents: number; downtime_s: number }[];
  steps: { monitor_id: number; monitor: string; step: string; runs: number; failed: number; avg_ms: number | null; p95_ms: number | null }[];
}

// Real User Monitoring
export type RumRange = "24h" | "7d";
export interface RumProject { id: number; name: string; api_key: string; allowed_domains: string[]; rate_per_min: number; burst: number; created: number; sessions_24h?: number; events_24h?: number }
export interface RumSession { session_id: string; started: number; last_seen: number; user_id: string | null; release: string | null; sdk_version: string | null; duration_ms: number; views?: number; errors?: number }
export interface RumEvent { id: number; event_id: string; session_id: string; view_id: string | null; type: "view" | "action" | "resource" | "error"; ts: number; received: number; user_id: string | null; release: string | null; trace_id: string | null; sdk_version: string | null; url: string; data: Record<string, unknown> }
export interface RumSummary { count: number; p50: number | null; p75: number | null; p95: number | null }
export interface RumVitals { range: RumRange; views: number; sessions: number; vitals: Record<"lcp" | "fcp" | "cls" | "inp" | "ttfb" | "session_duration_ms", RumSummary> }
export interface RumErrorGroup { message: string; count: number; sessions: number; last_seen: number; last: RumEvent }
