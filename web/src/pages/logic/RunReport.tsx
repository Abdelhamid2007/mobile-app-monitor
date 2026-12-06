import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Printer } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { ResultBadge, TestResultCard } from "../../components/logic";
import { Button, ErrorBox, Kpi, PageHeader, Spinner } from "../../components/ui";
import { scoped } from "../../lib/api";
import { dateTime, duration } from "../../lib/format";
import type { RunDetail } from "../../lib/logic";

const TRIGGER: Record<string, string> = { manual: "lancée à la demande", release: "lancée par une release", weekly: "hebdomadaire", peak: "avant un pic", continuous: "en continu" };

export default function RunReport() {
  const { id } = useParams();
  const q = useQuery({ queryKey: ["logic-run", id], queryFn: () => scoped<RunDetail>(`/api/logic/runs/${id}`),
    refetchInterval: (query) => ["queued", "running"].includes(query.state.data?.status ?? "") ? 2000 : false });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const r = q.data!;
  const done = new Set(r.results.map((x) => x.id));
  const pending = r.plan.filter(([t]) => !done.has(t));
  return <>
    <Link to={`/app/logic/${r.suite.id}`} className="mb-4 inline-flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-800 print:hidden"><ArrowLeft className="size-4" />{r.suite.name}</Link>
    <PageHeader title={<span className="flex items-center gap-3">Rapport n° {r.id}<ResultBadge status={r.status} /></span>}
      subtitle={<>{r.suite.base_url} · {r.environment} · {TRIGGER[r.trigger] ?? r.trigger}{r.label ? ` · ${r.label}` : ""} · {dateTime(r.created)}{r.finished && r.started ? ` · durée ${duration(r.finished - r.started)}` : ""}</>}
      actions={<Button variant="secondary" className="print:hidden" onClick={() => window.print()}><Printer className="size-4" />Imprimer / PDF</Button>} />
    <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
      <Kpi label="Réussis" value={r.counts.passed} tone={r.counts.passed ? "good" : undefined} />
      <Kpi label="Échoués" value={r.counts.failed} tone={r.counts.failed ? "critical" : "good"} />
      <Kpi label="Erreurs de profil" value={r.counts.error} tone={r.counts.error ? "warning" : undefined} />
      <Kpi label="Non joués" value={r.counts.skipped} hint="Production, planification ou accord manquant" />
    </div>
    <div className="space-y-3">
      {r.results.map((x) => <TestResultCard key={x.id} r={x} />)}
      {pending.map(([t]) => <div key={t} className="flex items-center gap-3 rounded-xl bg-white px-5 py-4 text-sm ring-1 ring-zinc-200/80"><ResultBadge status={r.status === "queued" ? "queued" : "running"} />{t}</div>)}
    </div>
  </>;
}
