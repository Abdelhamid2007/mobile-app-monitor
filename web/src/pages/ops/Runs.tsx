import { useQuery } from "@tanstack/react-query";
import { ChevronRight, FlaskConical, Lock } from "lucide-react";
import { Link } from "react-router-dom";
import { IssuesBySeverity, ScoreTrend } from "../../components/charts";
import { RunState, SeverityBadge } from "../../components/runs";
import { Card, Empty, ErrorBox, PageHeader, Spinner } from "../../components/ui";
import { api, isStaff, type RunSummary, type Severity } from "../../lib/api";
import { dateTime } from "../../lib/format";
import { useSession } from "../../lib/session";

export default function Runs() {
  const { me } = useSession();
  const staff = isStaff(me?.role);
  const base = staff ? "/admin/runs" : "/app/tests";
  const q = useQuery({ queryKey: ["runs"], queryFn: () => api<{ runs: RunSummary[]; github_error: string; can_read_results: boolean }>("/api/runs"), refetchInterval: 30_000 });
  const st = useQuery({ queryKey: ["runs-stats"], enabled: staff, queryFn: () => api<{ runs: RunSummary[] }>("/api/runs/stats") });
  const trend = staff ? st.data?.runs : q.data?.runs.filter((r) => r.collected).slice().reverse();
  return (
    <>
      <PageHeader title={staff ? "Résultats des tests IA" : "Tests IA"} subtitle={staff ? "Chaque campagne lancée sur les runners, ses personas, leurs écrans et les problèmes trouvés."
        : "Les campagnes de testeurs IA menées sur ton application : écrans, problèmes trouvés et avis de chaque persona."} />
      <ErrorBox error={q.error} />
      {q.data?.github_error && <div className="mb-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-amber-200">{q.data.github_error}</div>}
      {staff && q.data && !q.data.can_read_results && <div className="mb-4 flex gap-2 rounded-lg bg-zinc-50 p-3 text-sm text-zinc-700 ring-1 ring-zinc-200"><Lock className="mt-0.5 size-4 shrink-0" />
        Les résultats sont chiffrés. Indique au serveur la clé privée créée par setup.sh (variable RESULTS_PRIVATE_KEY) pour les afficher ici.</div>}
      {q.isLoading ? <Spinner /> : !q.data?.runs.length ? <Empty icon={<FlaskConical className="size-6" />} title="Aucune campagne">{staff ? "Lance une campagne depuis « Lancer des tests IA »." : "Ton fournisseur n'a pas encore partagé de campagne."}</Empty> : <div className="space-y-6">
        {trend && trend.length > 0 && <div className="grid gap-6 lg:grid-cols-2">
          <Card title="Note moyenne des personas (sur 10)"><ScoreTrend runs={trend} /></Card>
          <Card title="Problèmes trouvés par gravité"><IssuesBySeverity runs={trend} /></Card>
        </div>}
        <Card padded={false}><ul className="divide-y divide-zinc-100">{q.data.runs.map((r) => (
          <li key={r.run_id}><Link to={`${base}/${r.run_id}`} className="flex flex-wrap items-center gap-x-4 gap-y-1 px-5 py-3.5 hover:bg-zinc-50">
            <div className="min-w-0 flex-1"><div className="flex items-center gap-2"><span className="font-medium text-zinc-900">{r.title || "Agent testers"}</span><span className="text-xs text-zinc-500">#{r.run_id}</span></div>
              <div className="text-xs text-zinc-500">{dateTime(r.created)}{staff && ` · ${r.org ?? "interne"}`}</div></div>
            {r.collected ? <div className="flex items-center gap-3 text-sm">
              <span className="text-zinc-600">{r.personas} persona{r.personas > 1 ? "s" : ""}</span>
              {r.score !== null && <span className="font-medium tabular-nums">{r.score.toLocaleString("fr-FR")}/10</span>}
              {(["blocker", "major"] as Severity[]).filter((s) => r.issues[s]).map((s) => <span key={s} className="flex items-center gap-1 text-xs">{r.issues[s]}<SeverityBadge severity={s} /></span>)}
            </div> : <span className="text-xs text-zinc-400">résultats non récupérés</span>}
            <RunState status={r.status} conclusion={r.conclusion} /><ChevronRight className="size-4 text-zinc-400" />
          </Link></li>))}</ul></Card>
      </div>}
    </>
  );
}
