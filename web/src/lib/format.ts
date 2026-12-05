const TZ = "Africa/Casablanca";

export const pct = (v: number | null | undefined, digits = 2) =>
  v === null || v === undefined ? "–" : `${v.toLocaleString("fr-FR", { minimumFractionDigits: digits, maximumFractionDigits: digits })} %`;

export const ms = (v: number | null | undefined) =>
  v === null || v === undefined ? "–" : v >= 1000 ? `${(v / 1000).toLocaleString("fr-FR", { maximumFractionDigits: 2 })} s` : `${Math.round(v)} ms`;

export const dateTime = (ts: number | null | undefined) =>
  ts ? new Date(ts * 1000).toLocaleString("fr-FR", { timeZone: TZ, day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "–";

export const shortTime = (ts: number, withDay = false) =>
  new Date(ts * 1000).toLocaleString("fr-FR", { timeZone: TZ, ...(withDay ? { day: "2-digit", month: "2-digit" } : {}), hour: "2-digit", minute: "2-digit" });

export const day = (ts: number) => new Date(ts * 1000).toLocaleDateString("fr-FR", { timeZone: "UTC", day: "2-digit", month: "short" });

export function ago(ts: number | null | undefined) {
  if (!ts) return "jamais";
  const s = Math.max(0, Date.now() / 1000 - ts);
  if (s < 60) return "à l'instant";
  if (s < 3600) return `il y a ${Math.floor(s / 60)} min`;
  if (s < 86400) return `il y a ${Math.floor(s / 3600)} h`;
  return `il y a ${Math.floor(s / 86400)} j`;
}

export function duration(seconds: number) {
  const m = Math.round(seconds / 60);
  if (m < 60) return `${m} min`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h} h ${String(m % 60).padStart(2, "0")}`;
  return `${Math.floor(h / 24)} j ${h % 24} h`;
}

export const mad = (v: number | null | undefined) => v === null || v === undefined ? "Sur devis" : `${v.toLocaleString("fr-FR")} MAD`;
export const bytes = (v: number) => v > 1e9 ? `${(v / 1e9).toFixed(1)} Go` : v > 1e6 ? `${(v / 1e6).toFixed(1)} Mo` : `${Math.round(v / 1e3)} Ko`;
