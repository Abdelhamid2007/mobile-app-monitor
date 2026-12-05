import { useQuery } from "@tanstack/react-query";
import { Activity, AlertTriangle, Clock, Gauge, Timer, Wrench } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { DailyIncidents, DailyTimes, DailyUptime } from "../components/charts";
import { Card, ErrorBox, Kpi, PageHeader, Segmented, Spinner } from "../components/ui";
import { scoped, type OrgStats } from "../lib/api";
import { duration, ms, pct } from "../lib/format";

const RANGES = [{ value: 7, label: "7 j" }, { value: 30, label: "30 j" }, { value: 90, label: "90 j" }];

export default function Stats() {
  const [days, setDays] = useState(30);
  const q = useQuery({ queryKey: ["stats", days], queryFn: () => scoped<OrgStats>(`/api/stats?days=${days}`), refetchInterval: 120_000 });
  const t = q.data?.totals;
  const tone = (u: number | null | undefined) => u === null || u === undefined ? undefined : u >= 99.5 ? "good" : u >= 95 ? "warning" : "critical";
  return (
    <>
      <PageHeader title="Statistiques" subtitle="Disponibilité, temps de réponse, incidents et étapes des scénarios, jour par jour."
        actions={<Segmented value={days} onChange={setDays} options={RANGES} />} />
      <ErrorBox error={q.error} />
      {q.isLoading || !q.data ? <Spinner /> : <div className="space-y-6">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-6">
          <Kpi label="Disponibilité" value={pct(t!.uptime)} tone={tone(t!.uptime)} icon={<Activity className="size-4" />} hint={`${t!.checks.toLocaleString("fr-FR")} vérifications`} />
          <Kpi label="Temps moyen" value={ms(t!.avg_ms)} icon={<Timer className="size-4" />} />
          <Kpi label="p95" value={ms(t!.p95_ms)} icon={<Gauge className="size-4" />} hint="95 % plus rapides" />
          <Kpi label="Incidents" value={t!.incidents} tone={t!.incidents ? "critical" : undefined} icon={<AlertTriangle className="size-4" />} />
          <Kpi label="Panne cumulée" value={t!.downtime_s ? duration(t!.downtime_s) : "aucune"} icon={<Clock className="size-4" />} />
          <Kpi label="Temps de rétablissement" value={t!.mttr_s ? duration(t!.mttr_s) : "–"} icon={<Wrench className="size-4" />} hint="moyen (MTTR)" />
        </div>
        <div className="grid gap-6 xl:grid-cols-2">
          <Card title="Disponibilité par jour"><DailyUptime daily={q.data.daily} /></Card>
          <Card title="Temps de réponse par jour"><DailyTimes daily={q.data.daily} /></Card>
          <Card title="Incidents par jour"><DailyIncidents daily={q.data.daily} /></Card>
          <Card title="Par service" padded={false}>
            <div className="overflow-x-auto"><table className="w-full text-sm [&_td+td]:whitespace-nowrap">
              <thead className="text-left text-xs uppercase tracking-wide text-zinc-500"><tr className="border-b border-zinc-100">
                <th className="px-5 py-2.5 font-medium">Service</th><th className="px-3 py-2.5 text-right font-medium">Dispo.</th>
                <th className="px-3 py-2.5 text-right font-medium">Moyen</th><th className="px-3 py-2.5 text-right font-medium">p95</th>
                <th className="px-5 py-2.5 text-right font-medium">Incidents</th></tr></thead>
              <tbody className="divide-y divide-zinc-100 tabular-nums">{q.data.monitors.map((m) => (
                <tr key={m.id} className="hover:bg-zinc-50"><td className="px-5 py-2.5"><Link className="hover:underline" to={`/app/monitors/${m.id}`}>{m.name}</Link></td>
                  <td className="px-3 py-2.5 text-right">{pct(m.uptime)}</td><td className="px-3 py-2.5 text-right">{ms(m.avg_ms)}</td>
                  <td className="px-3 py-2.5 text-right">{ms(m.p95_ms)}</td><td className="px-5 py-2.5 text-right">{m.incidents}{m.downtime_s > 0 && <span className="text-zinc-500"> · {duration(m.downtime_s)}</span>}</td></tr>))}</tbody>
            </table></div>
          </Card>
        </div>
        {q.data.steps.length > 0 && <Card title="Étapes des scénarios" padded={false}>
          <div className="overflow-x-auto"><table className="w-full text-sm [&_td+td]:whitespace-nowrap">
            <thead className="text-left text-xs uppercase tracking-wide text-zinc-500"><tr className="border-b border-zinc-100">
              <th className="px-5 py-2.5 font-medium">Scénario</th><th className="px-3 py-2.5 font-medium">Étape</th>
              <th className="px-3 py-2.5 text-right font-medium">Exécutions</th><th className="px-3 py-2.5 text-right font-medium">Échecs</th>
              <th className="px-3 py-2.5 text-right font-medium">Moyen</th><th className="px-5 py-2.5 text-right font-medium">p95</th></tr></thead>
            <tbody className="divide-y divide-zinc-100 tabular-nums">{q.data.steps.map((s, i) => (
              <tr key={i} className="hover:bg-zinc-50"><td className="px-5 py-2.5">{s.monitor}</td><td className="px-3 py-2.5">{s.step}</td>
                <td className="px-3 py-2.5 text-right">{s.runs}</td>
                <td className={`px-3 py-2.5 text-right ${s.failed ? "font-medium text-red-700" : ""}`}>{s.failed}{s.failed > 0 && ` (${pct((100 * s.failed) / s.runs, 1)})`}</td>
                <td className="px-3 py-2.5 text-right">{ms(s.avg_ms)}</td><td className="px-5 py-2.5 text-right">{ms(s.p95_ms)}</td></tr>))}</tbody>
          </table></div>
        </Card>}
      </div>}
    </>
  );
}
