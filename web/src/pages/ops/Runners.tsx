import { useQuery } from "@tanstack/react-query";
import { CalendarClock, ChevronRight, Cpu, Globe, Route, Server } from "lucide-react";
import { Link } from "react-router-dom";
import { cadenceLabel } from "../../components/ScheduleFields";
import { RunState, elapsed } from "../../components/runs";
import { Card, Empty, ErrorBox, Kpi, PageHeader, Spinner } from "../../components/ui";
import { api, type GhRun, type Schedule } from "../../lib/api";
import { ago, dateTime } from "../../lib/format";
import type { Overview } from "../admin/types";

interface RunnersData { active: GhRun[]; recent: GhRun[]; github_error: string; scheduler: Overview["scheduler"] & { campaigns_launched?: number };
  queue: { id: number; name: string; type: string; org: string; org_id: number; due: number; last: number | null }[]; schedules: Schedule[] }

export default function Runners() {
  const q = useQuery({ queryKey: ["runners"], queryFn: () => api<RunnersData>("/api/ops/runners"), refetchInterval: 10_000 });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const d = q.data!;
  const jobs = d.active.flatMap((r) => r.jobs ?? []);
  const busy = jobs.filter((j) => j.status === "in_progress").length;
  const waiting = jobs.filter((j) => j.status === "queued" || j.status === "waiting").length;
  const s = d.scheduler;
  const late = s?.last_round ? Date.now() / 1000 - s.last_round > 3 * (s.every_s || 30) : true;
  return (
    <>
      <PageHeader title="Runners" subtitle="Ce qui tourne maintenant : les jobs des testeurs IA sur les runners GitHub, et l'ordonnanceur local qui vérifie les sites et les scénarios. Actualisé toutes les 10 secondes." />
      {d.github_error && <div className="mb-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-amber-200">{d.github_error}</div>}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Kpi label="Campagnes en cours" value={d.active.length} icon={<Cpu className="size-4" />} />
        <Kpi label="Runners occupés" value={busy} hint={`${waiting} job(s) en attente`} icon={<Server className="size-4" />} />
        <Kpi label="Ordonnanceur local" value={!s ? "arrêté" : late ? "en retard" : "actif"} tone={!s || late ? "warning" : "good"}
          hint={s ? `dernier tour ${ago(s.last_round)} · ${s.checks_last_round} vérif.` : "lancé avec --no-scheduler"} icon={<Route className="size-4" />} />
        <Kpi label="Campagnes programmées" value={d.schedules.length} hint={s?.campaigns_launched ? `${s.campaigns_launched} lancée(s) depuis le démarrage` : undefined} icon={<CalendarClock className="size-4" />} />
      </div>
      <div className="mt-6 grid gap-6 xl:grid-cols-3">
        <div className="space-y-6 xl:col-span-2">
          <Card title="Runners GitHub en activité" padded={false}>
            {!d.active.length ? <div className="p-5"><Empty icon={<Server className="size-6" />} title="Aucun runner occupé">Les campagnes lancées apparaissent ici avec chaque job, son runner et son étape en cours.</Empty></div> :
              <ul className="divide-y divide-zinc-100">{d.active.map((r) => (
                <li key={r.id} className="px-5 py-4">
                  <Link to={`/admin/runs/${r.id}`} className="flex items-center gap-3 hover:underline"><span className="font-medium">{r.title}</span><span className="text-xs text-zinc-500">#{r.id} · {elapsed(r.created)}</span>
                    <span className="ml-auto"><RunState status={r.status} conclusion={r.conclusion} /></span></Link>
                  <ul className="mt-3 grid gap-2 sm:grid-cols-2">{(r.jobs ?? []).map((j) => {
                    const done = j.steps.filter((x) => x.status === "completed").length;
                    const cur = j.steps.find((x) => x.status === "in_progress");
                    return <li key={j.id} className="rounded-lg bg-zinc-50 p-3 ring-1 ring-zinc-200">
                      <div className="flex items-center gap-2"><span className="min-w-0 flex-1 truncate text-sm font-medium">{j.name}</span><RunState status={j.status} conclusion={j.conclusion} small /></div>
                      <div className="mt-1 flex items-center gap-1 text-xs text-zinc-500"><Server className="size-3" />{j.runner || "en attente"} · {elapsed(j.started, j.completed)}</div>
                      <div className="mt-2 h-1.5 rounded-full bg-zinc-200"><div className="h-1.5 rounded-full bg-[#257de0]" style={{ width: `${j.steps.length ? (100 * done) / j.steps.length : 0}%` }} /></div>
                      <div className="mt-1 truncate text-xs text-zinc-600">{cur?.name ?? `${done}/${j.steps.length} étapes`}</div></li>;
                  })}</ul>
                </li>))}</ul>}
          </Card>
          <Card title="Dernières campagnes terminées" padded={false}>
            {!d.recent.length ? <p className="p-5 text-sm text-zinc-500">Aucune.</p> : <ul className="divide-y divide-zinc-100">{d.recent.map((r) => (
              <li key={r.id}><Link to={`/admin/runs/${r.id}`} className="flex items-center gap-3 px-5 py-3 text-sm hover:bg-zinc-50">
                <span className="min-w-0 flex-1 truncate">{r.title} <span className="text-xs text-zinc-500">#{r.id}</span></span>
                <span className="text-xs text-zinc-500">{elapsed(r.created, r.updated)}</span><RunState status={r.status} conclusion={r.conclusion} /><ChevronRight className="size-4 text-zinc-400" /></Link></li>))}</ul>}
          </Card>
        </div>
        <div className="space-y-6">
          <Card title="File de l'ordonnanceur local" padded={false}>
            {!d.queue.length ? <p className="p-5 text-sm text-zinc-500">Aucun service actif.</p> : <ul className="divide-y divide-zinc-100 text-sm">{d.queue.map((m) => (
              <li key={m.id} className="flex items-center gap-3 px-5 py-2.5">{m.type === "journey" ? <Route className="size-4 text-zinc-400" /> : <Globe className="size-4 text-zinc-400" />}
                <div className="min-w-0 flex-1"><div className="truncate text-zinc-900">{m.name}</div><div className="truncate text-xs text-zinc-500">{m.org}</div></div>
                <span className="text-xs tabular-nums text-zinc-600">{m.due <= Date.now() / 1000 + 5 ? "maintenant" : `dans ${Math.max(1, Math.round((m.due - Date.now() / 1000) / 60))} min`}</span></li>))}</ul>}
          </Card>
          <Card title="Prochaines campagnes programmées" padded={false} action={<Link to="/admin/schedules" className="text-xs text-brand-700 hover:underline">Planning</Link>}>
            {!d.schedules.length ? <p className="p-5 text-sm text-zinc-500">Rien de programmé.</p> : <ul className="divide-y divide-zinc-100 text-sm">{d.schedules.map((x) => (
              <li key={x.id} className="px-5 py-2.5"><div className="font-medium text-zinc-900">{x.name}</div>
                <div className="text-xs text-zinc-500">{cadenceLabel(x)} · prochaine : {dateTime(x.next_run)}</div></li>))}</ul>}
          </Card>
        </div>
      </div>
    </>
  );
}
