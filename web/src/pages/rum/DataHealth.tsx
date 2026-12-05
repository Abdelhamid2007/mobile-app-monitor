import { useQuery } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, CircleCheck, CircleX, HeartPulse, Unlink } from "lucide-react";
import { useState } from "react";
import { useParams } from "react-router-dom";
import { AcceptedDroppedChart } from "../../components/healthCharts";
import { Card, ErrorBox, Kpi, Segmented, Spinner } from "../../components/ui";
import { healthSamples, healthSeries, healthSummary, type HealthRange, type HealthSample } from "../../lib/dataHealth";
import { RANGES } from "./ProjectOverview";
import { ago, dateTime, pct } from "../../lib/format";

const FIELDS = [
  { key: "user_id", label: "user_id", hint: "utilisateur connecté" },
  { key: "release", label: "app_version / release", hint: "version de l'application" },
  { key: "trace_id", label: "trace_id", hint: "lien avec les traces backend" },
] as const;
const n = (v: number) => v.toLocaleString("fr-FR");
const th = "px-3 py-2.5 font-medium", td = "px-3 py-2.5", num = "whitespace-nowrap text-right tabular-nums";

function tone(v: number | null | undefined, good: number, warn: number, higherIsBetter = true) {
  if (v === null || v === undefined) return undefined;
  const x = higherIsBetter ? v : -v, g = higherIsBetter ? good : -good, w = higherIsBetter ? warn : -warn;
  return x >= g ? "good" : x >= w ? "warning" : "critical";
}

function Bar({ value }: { value: number | null }) {
  return <div className="h-2 w-full rounded-full bg-zinc-100"><div className="h-2 rounded-full bg-[#257de0]" style={{ width: `${value ?? 0}%` }} /></div>;
}

function Sample({ s }: { s: HealthSample }) {
  const [open, setOpen] = useState(false);
  let pretty = s.preview;
  try { pretty = JSON.stringify(JSON.parse(s.preview), null, 2); } catch { /* cut preview: shown as is */ }
  return (
    <li className="border-b border-zinc-100 last:border-0">
      <button onClick={() => setOpen(!open)} aria-expanded={open} className="flex w-full items-center gap-3 px-5 py-2.5 text-left text-sm hover:bg-zinc-50">
        {open ? <ChevronDown className="size-4 shrink-0 text-zinc-400" /> : <ChevronRight className="size-4 shrink-0 text-zinc-400" />}
        <span className="w-32 shrink-0 tabular-nums text-zinc-600">{dateTime(s.ts)}</span>
        <span className="w-36 shrink-0 rounded bg-red-50 px-1.5 py-0.5 font-mono text-xs text-red-800 ring-1 ring-red-200">{s.error_code}</span>
        <span className="w-20 shrink-0 font-mono text-xs text-zinc-500">{s.sdk_version || "–"}</span>
        <span className="min-w-0 flex-1 truncate text-zinc-700" title={s.page_url}>{s.page_url || "URL inconnue"}</span>
      </button>
      {open && <pre className="mx-5 mb-3 max-h-72 overflow-auto rounded-lg bg-zinc-950 p-3 text-xs text-zinc-100">{pretty}</pre>}
    </li>
  );
}

export default function DataHealth() {
  const { projectId = "" } = useParams();
  const [range, setRange] = useState<HealthRange>("24h");
  const summary = useQuery({ queryKey: ["dh-summary", projectId, range], queryFn: () => healthSummary(projectId, range), refetchInterval: 60_000 });
  const series = useQuery({ queryKey: ["dh-series", projectId, range], queryFn: () => healthSeries(projectId, range), refetchInterval: 60_000 });
  const samples = useQuery({ queryKey: ["dh-samples", projectId], queryFn: () => healthSamples(projectId), refetchInterval: 15_000 });
  const s = summary.data;
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-zinc-500">Qualité des données reçues : événements acceptés, rejets et leur cause, liens entre événements et champs renseignés.</p>
        <Segmented value={range} onChange={setRange} options={RANGES} />
      </div>
      <ErrorBox error={summary.error || series.error || samples.error} />
      {summary.isLoading || !s ? (summary.error ? null : <Spinner />) : <div className="space-y-6">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          <Kpi label="Health Score" value={pct(s.health_score, 1)} tone={tone(s.health_score, 99, 95)} icon={<HeartPulse className="size-4" />}
            hint="acceptés × (1 − orphelins)" />
          <Kpi label="Événements acceptés" value={n(s.accepted)} icon={<CircleCheck className="size-4" />}
            hint={s.total ? `${pct(s.acceptance_rate, 1)} de ${n(s.total)} reçus` : "aucun événement reçu"} />
          <Kpi label="Événements rejetés" value={n(s.dropped)} tone={s.dropped ? "critical" : undefined} icon={<CircleX className="size-4" />}
            hint={s.drop_reasons[0] ? `surtout ${s.drop_reasons[0].code}` : "aucun rejet"} />
          <Kpi label="Taux d'orphelins" value={pct(s.orphan_rate, 1)} tone={tone(s.orphan_rate, 1, 5, false)} icon={<Unlink className="size-4" />}
            hint={s.integrity_at ? `${n(s.orphan_events)} sur ${n(s.child_events)} · calculé ${ago(s.integrity_at)}` : "calculé toutes les 15 min"} />
        </div>
        <Card title="Acceptés et rejetés">
          {series.data ? <AcceptedDroppedChart points={series.data.points} long={range === "7d"} /> : <Spinner />}
        </Card>
        <div className="grid gap-6 xl:grid-cols-2">
          <Card title="Causes de rejet" padded={false}>
            {s.drop_reasons.length ? <div className="overflow-x-auto"><table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wide text-zinc-500"><tr className="border-b border-zinc-100">
                <th className={`${th} pl-5`}>Code</th><th className={th}>Signification</th><th className={`${th} text-right`}>Nombre</th><th className={`${th} pr-5 text-right`}>Part</th></tr></thead>
              <tbody className="divide-y divide-zinc-100">{s.drop_reasons.map((r) => (
                <tr key={r.code}><td className={`${td} pl-5 font-mono text-xs`}>{r.code}</td><td className={`${td} text-zinc-600`}>{r.meaning}</td>
                  <td className={`${td} ${num}`}>{n(r.count)}</td><td className={`${td} pr-5 ${num}`}>{pct(r.share, 1)}</td></tr>))}</tbody>
            </table></div> : <p className="px-5 py-8 text-center text-sm text-zinc-400">Aucun événement rejeté sur cette période.</p>}
          </Card>
          <Card title="Champs renseignés" padded={false}>
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase tracking-wide text-zinc-500"><tr className="border-b border-zinc-100">
                <th className={`${th} pl-5`}>Champ</th><th className={`${th} w-1/3`} aria-label="Barre" /><th className={`${th} pr-5 text-right`}>Événements valides</th></tr></thead>
              <tbody className="divide-y divide-zinc-100">{FIELDS.map((f) => (
                <tr key={f.key}><td className={`${td} pl-5`}><div className="font-mono text-xs">{f.label}</div><div className="text-xs text-zinc-500">{f.hint}</div></td>
                  <td className={td}><Bar value={s.completeness[f.key]} /></td>
                  <td className={`${td} pr-5 ${num}`}>{pct(s.completeness[f.key], 1)}</td></tr>))}</tbody>
            </table>
            <p className="border-t border-zinc-100 px-5 py-2.5 text-xs text-zinc-500">
              {s.completeness_events ? `Sur ${n(s.completeness_events)} événements valides, mesuré toutes les 15 minutes.` : "Mesuré toutes les 15 minutes sur les événements valides."}</p>
          </Card>
        </div>
        <Card title="Derniers événements rejetés" action={<span className="text-xs text-zinc-500">20 derniers · données personnelles masquées · gardés 24 h</span>} padded={false}>
          {samples.data?.samples.length ? <ul>{samples.data.samples.map((x) => <Sample key={x.id} s={x} />)}</ul>
            : <p className="px-5 py-8 text-center text-sm text-zinc-400">Aucun rejet récent.</p>}
        </Card>
      </div>}
    </>
  );
}
