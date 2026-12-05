import { useQuery } from "@tanstack/react-query";
import { useState } from "react";
import { useParams } from "react-router-dom";
import { Card, ErrorBox, Modal, Segmented, Spinner } from "../../components/ui";
import { scoped, type RumEvent, type RumRange, type RumSession } from "../../lib/api";
import { ago, dateTime, ms } from "../../lib/format";
import { RANGES } from "./ProjectOverview";

const TYPE: Record<RumEvent["type"], string> = { view: "Page", action: "Clic", resource: "Appel", error: "Erreur" };

function detail(e: RumEvent) {
  const d = e.data as Record<string, string | number | undefined>;
  if (e.type === "error") return String(d.message ?? "");
  if (e.type === "resource") return `${d.method ?? ""} ${d.name ?? ""} → ${d.status ?? "?"} (${ms(Number(d.duration ?? 0))})`;
  if (e.type === "action") return String(d.target ?? d.name ?? "");
  return e.url;
}

function SessionDetail({ projectId, sessionId }: { projectId: string; sessionId: string }) {
  const q = useQuery({ queryKey: ["rum-session", projectId, sessionId],
    queryFn: () => scoped<{ session: RumSession; events: RumEvent[] }>(`/api/projects/${projectId}/sessions/${encodeURIComponent(sessionId)}`) });
  if (q.isLoading) return <Spinner />;
  if (q.error || !q.data) return <ErrorBox error={q.error} />;
  return (
    <ol className="max-h-[60vh] space-y-1 overflow-y-auto text-sm">{q.data.events.map((e) => (
      <li key={e.id} className="flex gap-3 rounded-md px-2 py-1.5 hover:bg-zinc-50">
        <span className="w-20 shrink-0 tabular-nums text-zinc-500">{new Date(e.ts * 1000).toLocaleTimeString("fr-FR")}</span>
        <span className={`w-16 shrink-0 font-medium ${e.type === "error" ? "text-red-700" : ""}`}>{TYPE[e.type]}</span>
        <span className="min-w-0 break-all">{detail(e)}{e.trace_id && <span className="ml-2 font-mono text-xs text-zinc-400">trace {e.trace_id.slice(0, 8)}…</span>}</span>
      </li>))}</ol>
  );
}

export default function ProjectSessions() {
  const { projectId = "" } = useParams();
  const [range, setRange] = useState<RumRange>("24h");
  const [open, setOpen] = useState<string | null>(null);
  const q = useQuery({ queryKey: ["rum-sessions", projectId, range], queryFn: () => scoped<{ sessions: RumSession[] }>(`/api/projects/${projectId}/sessions?range=${range}&limit=200`), refetchInterval: 30_000 });
  return (
    <div className="space-y-4">
      <div className="flex justify-end"><Segmented value={range} onChange={setRange} options={RANGES} /></div>
      <ErrorBox error={q.error} />
      <Card padded={false}>
        {!q.data ? <Spinner /> : !q.data.sessions.length ? <div className="px-5 py-8 text-center text-sm text-zinc-500">Aucune session sur la période.</div> : (
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-zinc-500"><tr className="border-b border-zinc-100">
              <th className="px-5 py-2.5 font-medium">Début</th><th className="px-3 py-2.5 font-medium">Utilisateur</th>
              <th className="px-3 py-2.5 font-medium">Version</th><th className="px-3 py-2.5 text-right font-medium">Pages</th>
              <th className="px-3 py-2.5 text-right font-medium">Erreurs</th><th className="px-3 py-2.5 text-right font-medium">Durée</th>
              <th className="px-5 py-2.5 text-right font-medium">Dernière activité</th></tr></thead>
            <tbody className="divide-y divide-zinc-100 tabular-nums">{q.data.sessions.map((s) => (
              <tr key={s.session_id} className="cursor-pointer hover:bg-zinc-50" onClick={() => setOpen(s.session_id)}>
                <td className="px-5 py-2.5">{dateTime(s.started)}</td><td className="px-3 py-2.5">{s.user_id || <span className="text-zinc-400">anonyme</span>}</td>
                <td className="px-3 py-2.5">{s.release || "–"}</td><td className="px-3 py-2.5 text-right">{s.views}</td>
                <td className={`px-3 py-2.5 text-right ${s.errors ? "font-medium text-red-700" : ""}`}>{s.errors}</td>
                <td className="px-3 py-2.5 text-right">{ms(s.duration_ms)}</td><td className="px-5 py-2.5 text-right text-zinc-500">{ago(s.last_seen)}</td></tr>))}</tbody>
          </table></div>)}
      </Card>
      <Modal open={!!open} title="Parcours de la session" onClose={() => setOpen(null)} xl>
        {open && <SessionDetail projectId={projectId} sessionId={open} />}
      </Modal>
    </div>
  );
}
