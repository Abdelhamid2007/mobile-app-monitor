export interface Overview {
  totals: { clients: number; active_clients: number; monitors: number; journeys: number; users: number; checks_24h: number; failed_24h: number; avg_ms_24h: number | null; open_incidents: number; mrr_mad: number };
  hourly: { hour: number; checks: number; failed: number }[];
  clients: { id: number; name: string; slug: string; plan: string; active: boolean; monitors: number; down: number; uptime_24h: number | null; users: number; last_login: number | null; created: number }[];
  open_incidents: { org: string; org_id: number; monitor: string; monitor_id: number; started: number; cause: string }[];
  scheduler: { started: number | null; last_round: number | null; last_duration_s: number | null; rounds: number; checks_last_round: number; errors: number; last_error: string; every_s: number } | null;
  system: { db_bytes: number; time: number; channels: { email: boolean; whatsapp: boolean; github: boolean } };
}
export interface Org { id: number; name: string; slug: string; plan: string; active: number; created: number; status_page_public: number;
  users: { id: number; email: string; name: string; role: string; last_login: number | null; passkeys?: number; password_login?: number }[] }
