// Business logic tests: types of the /api/logic endpoints
export type TestId = "concurrency" | "idempotency" | "authorization" | "outage" | "integrity" | "isolation" | "transitions";
export type ResultStatus = "passed" | "failed" | "error" | "skipped";
export type RunStatus = ResultStatus | "queued" | "running";
export type Trigger = "manual" | "release" | "weekly" | "peak" | "continuous";
export interface TestMeta { id: TestId; label: string; kind: "read" | "write"; goal: string }
export interface Template { id: string; label: string; notes: string; profile: Profile }
export interface Catalog { tests: TestMeta[]; triggers: Record<Trigger, string>; consent_days: number; consent_text: string; templates: Template[]; load_limits: { max_vus: number; max_duration_min: number } }
// eslint-disable-next-line @typescript-eslint/no-explicit-any
export type Profile = { base_url: string; environment: "staging" | "production"; platform?: string; notes?: string; [k: string]: any };
export interface Check { label: string; ok: boolean | null; detail: string }
export interface Exchange { client: string; action: string; method: string; url: string; status: number; ms: number; request: unknown; response: string; extracted: Record<string, unknown> }
export interface TestResult { id: TestId | "_"; label: string; goal?: string; mode: "full" | "read" | null; status: ResultStatus; summary: string; checks?: Check[]; evidence?: Exchange[]; shots?: { label: string; jpeg: string }[]; orders?: string[]; ms?: number }
export interface RunView { id: number; suite_id: number; trigger: Trigger; environment: string; status: RunStatus; label: string; created: number; started: number | null; finished: number | null; counts: Record<ResultStatus, number>; planned: number; results: TestResult[] }
export interface RunDetail extends RunView { suite: { id: number; name: string; base_url: string }; plan: [TestId, "full" | "read" | null, string][] }
export interface Consent { id: number; kind: "staging" | "load"; signer_name: string; text: string; created: number; expires: number; revoked: number | null; details: { base_url?: string; max_vus?: number; max_duration_min?: number; window_start?: number; window_end?: number } }
export interface Planning { continuous_minutes: number; next_continuous: number | null; weekly_active: boolean; weekly_day: number; weekly_hour: number; next_weekly: number | null; peaks: { at: number; label: string; done?: boolean }[]; peak_hours_before: number; ci_token: boolean }
export interface LoadRun { id: number; status: RunStatus; created: number; finished: number | null; params: { vus: number; duration_s: number; paths: string[]; p95_ms: number }; result: { ok?: boolean; error?: string; requests?: number; rps?: number; avg_ms?: number; p95_ms?: number; max_ms?: number; error_rate?: number } }
export interface Suite {
  id: number; name: string; platform: string; environment: "staging" | "production"; base_url: string; tests: TestId[];
  planning: Planning; consent: Consent | null; last_run: RunView | null; coverage: Record<TestId, string[]>;
  profile?: Profile; secrets?: Record<string, boolean>; runs?: RunView[]; latest?: Partial<Record<TestId, { status: ResultStatus; summary: string; run_id: number; at: number }>>;
  consents?: Consent[]; load_consent?: Consent | null; loads?: LoadRun[];
}

export const STATUS_LABEL: Record<RunStatus, string> = { passed: "Réussi", failed: "Échoué", error: "Erreur", skipped: "Non joué", queued: "En attente", running: "En cours" };
export const PLATFORM_LABEL: Record<string, string> = { woocommerce: "WooCommerce", shopify: "Shopify", youcan: "YouCan", custom: "Sur mesure" };
