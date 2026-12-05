import { useQuery } from "@tanstack/react-query";
import { Bug, Gauge, MousePointerClick, Timer, Users } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router-dom";
import { Card, ErrorBox, Kpi, Segmented, Spinner } from "../../components/ui";
import { scoped, type RumErrorGroup, type RumRange, type RumVitals } from "../../lib/api";
import { ago, ms } from "../../lib/format";

export const RANGES: { value: RumRange; label: string }[] = [{ value: "24h", label: "24 h" }, { value: "7d", label: "7 j" }];
const LABELS = { lcp: "LCP", fcp: "FCP", inp: "INP", ttfb: "TTFB", cls: "CLS" } as const;
// Google's "good" and "poor" thresholds for the 75th percentile
const LIMITS: Record<keyof typeof LABELS, [number, number]> = { lcp: [2500, 4000], fcp: [1800, 3000], inp: [200, 500], ttfb: [800, 1800], cls: [0.1, 0.25] };
const fmt = (k: keyof typeof LABELS, v: number | null) => v === null ? "–" : k === "cls" ? v.toFixed(3) : ms(v);
const tone = (k: keyof typeof LABELS, v: number | null) => v === null ? undefined : v <= LIMITS[k][0] ? "good" : v <= LIMITS[k][1] ? "warning" : "critical";

export default function ProjectOverview() {
  const { projectId } = useParams();
  const [range, setRange] = useState<RumRange>("24h");
  const vit = useQuery({ queryKey: ["rum-vitals", projectId, range], queryFn: () => scoped<RumVitals>(`/api/projects/${projectId}/vitals?range=${range}`), refetchInterval: 60_000 });
  const errs = useQuery({ queryKey: ["rum-errors", projectId, range], queryFn: () => scoped<{ errors: RumErrorGroup[] }>(`/api/projects/${projectId}/errors?range=${range}`), refetchInterval: 60_000 });
  const v = vit.data?.vitals;
  return (
    <div className="space-y-6">
      <div className="flex justify-end"><Segmented value={range} onChange={setRange} options={RANGES} /></div>
      <ErrorBox error={vit.error || errs.error} />
      {!vit.data || !v ? <Spinner /> : <>
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Kpi label="Sessions" value={vit.data.sessions.toLocaleString("fr-FR")} icon={<Users className="size-4" />} />
          <Kpi label="Pages vues" value={vit.data.views.toLocaleString("fr-FR")} icon={<MousePointerClick className="size-4" />} />
          <Kpi label="Durée de session p75" value={ms(v.session_duration_ms.p75)} hint={`p95 ${ms(v.session_duration_ms.p95)}`} icon={<Timer className="size-4" />} />
          <Kpi label="Erreurs JS" value={(errs.data?.errors.reduce((n, e) => n + e.count, 0) ?? 0).toLocaleString("fr-FR")} icon={<Bug className="size-4" />} />
        </div>
        <Card title="Web Vitals" padded={false}>
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-zinc-500"><tr className="border-b border-zinc-100">
              <th className="px-5 py-2.5 font-medium">Mesure</th><th className="px-3 py-2.5 text-right font-medium">p75</th>
              <th className="px-3 py-2.5 text-right font-medium">p95</th><th className="px-5 py-2.5 text-right font-medium">Pages mesurées</th></tr></thead>
            <tbody className="divide-y divide-zinc-100 tabular-nums">{(Object.keys(LABELS) as (keyof typeof LABELS)[]).map((k) => {
              const t = tone(k, v[k].p75);
              return <tr key={k}><td className="px-5 py-2.5 font-medium"><Gauge className="mr-2 inline size-4 text-zinc-400" />{LABELS[k]}</td>
                <td className={`px-3 py-2.5 text-right font-medium ${t === "good" ? "text-[#006c10]" : t === "warning" ? "text-amber-700" : t === "critical" ? "text-red-700" : ""}`}>{fmt(k, v[k].p75)}</td>
                <td className="px-3 py-2.5 text-right">{fmt(k, v[k].p95)}</td><td className="px-5 py-2.5 text-right">{v[k].count}</td></tr>;
            })}</tbody>
          </table></div>
        </Card>
      </>}
      <Card title="Erreurs les plus fréquentes" padded={false}>
        {!errs.data ? <Spinner /> : !errs.data.errors.length ? <div className="px-5 py-8 text-center text-sm text-zinc-500">Aucune erreur sur la période.</div> : (
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-zinc-500"><tr className="border-b border-zinc-100">
              <th className="px-5 py-2.5 font-medium">Message</th><th className="px-3 py-2.5 text-right font-medium">Occurrences</th>
              <th className="px-3 py-2.5 text-right font-medium">Sessions</th><th className="px-5 py-2.5 text-right font-medium">Dernière</th></tr></thead>
            <tbody className="divide-y divide-zinc-100 tabular-nums">{errs.data.errors.slice(0, 20).map((e) => (
              <tr key={e.message}><td className="max-w-xl truncate px-5 py-2.5 font-mono text-xs" title={e.message}>{e.message}</td>
                <td className="px-3 py-2.5 text-right">{e.count}</td><td className="px-3 py-2.5 text-right">{e.sessions}</td>
                <td className="px-5 py-2.5 text-right text-zinc-500">{ago(e.last_seen)}</td></tr>))}</tbody>
          </table></div>)}
      </Card>
    </div>
  );
}
