import { clsx } from "clsx";
import { Ban, CheckCircle2, CircleDashed, Clock, Loader2, XCircle } from "lucide-react";
import type { Severity } from "../lib/api";
import { SEVERITY } from "./charts";

// GitHub run or job state: icon + label, never color alone
export function RunState({ status, conclusion, small }: { status: string | null; conclusion: string | null; small?: boolean }) {
  const s = status !== "completed"
    ? status === "queued" || status === "waiting" || status === "pending" || status === "requested"
      ? { label: "En file", Icon: Clock, cls: "bg-zinc-100 text-zinc-700 ring-zinc-200", spin: false }
      : status ? { label: "En cours", Icon: Loader2, cls: "bg-blue-50 text-blue-800 ring-blue-200", spin: true }
        : { label: "Inconnu", Icon: CircleDashed, cls: "bg-zinc-100 text-zinc-600 ring-zinc-200", spin: false }
    : conclusion === "success" ? { label: "Réussi", Icon: CheckCircle2, cls: "bg-green-50 text-[#006c10] ring-green-200", spin: false }
      : conclusion === "cancelled" ? { label: "Annulé", Icon: Ban, cls: "bg-zinc-100 text-zinc-700 ring-zinc-200", spin: false }
        : conclusion === "skipped" ? { label: "Ignoré", Icon: CircleDashed, cls: "bg-zinc-100 text-zinc-600 ring-zinc-200", spin: false }
          : { label: "Échoué", Icon: XCircle, cls: "bg-red-50 text-red-800 ring-red-200", spin: false };
  return <span className={clsx("inline-flex items-center gap-1 rounded-full font-medium ring-1", small ? "px-1.5 py-0 text-[11px]" : "px-2 py-0.5 text-xs", s.cls)}>
    <s.Icon className={clsx(small ? "size-3" : "size-3.5", s.spin && "animate-spin")} />{s.label}</span>;
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  const s = SEVERITY[severity];
  return <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-full bg-white px-2 py-0.5 text-xs font-medium text-zinc-700 ring-1 ring-zinc-200">
    <span className="size-2 rounded-full" style={{ background: s.color }} />{s.label}</span>;
}

export const isoTs = (iso?: string | null) => (iso ? Date.parse(iso) / 1000 : null);
export function elapsed(start?: string | null, end?: string | null) {
  const a = isoTs(start); if (!a) return "–";
  const s = Math.max(0, (isoTs(end) ?? Date.now() / 1000) - a);
  return s < 60 ? `${Math.round(s)} s` : s < 3600 ? `${Math.floor(s / 60)} min ${String(Math.round(s % 60)).padStart(2, "0")}` : `${Math.floor(s / 3600)} h ${String(Math.floor((s % 3600) / 60)).padStart(2, "0")}`;
}
