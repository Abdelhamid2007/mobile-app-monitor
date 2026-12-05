// Types and calls of the Data Health API (one RUM project)
import { scoped } from "./api";

export type HealthRange = "24h" | "7d";
export interface DropReason { code: string; count: number; share: number; meaning: string }
export interface HealthSummary {
  project: { id: number; name: string }; range: HealthRange; generated_at: number;
  health_score: number | null; accepted: number; dropped: number; total: number; acceptance_rate: number | null;
  orphan_rate: number | null; child_events: number; orphan_events: number;
  completeness: { user_id: number | null; release: number | null; trace_id: number | null }; completeness_events: number;
  integrity_at: number | null; drop_reasons: DropReason[]; sdk_versions: { sdk_version: string; accepted: number; dropped: number }[];
}
export interface HealthPoint { ts: number; accepted: number; dropped: number }
export interface HealthSeries { range: HealthRange; step: number; points: HealthPoint[] }
export interface HealthSample { id: number; ts: number; error_code: string; sdk_version: string; page_url: string; preview: string }

const base = (id: string | number) => `/api/projects/${id}/data-health`;
export const healthSummary = (id: string | number, range: HealthRange) => scoped<HealthSummary>(`${base(id)}/summary?range=${range}`);
export const healthSeries = (id: string | number, range: HealthRange) => scoped<HealthSeries>(`${base(id)}/timeseries?range=${range}`);
export const healthSamples = (id: string | number) => scoped<{ samples: HealthSample[] }>(`${base(id)}/samples`);
