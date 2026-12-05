import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Activity, AlertTriangle, Banknote, Building2, CheckCircle2, Cpu, Database, Globe, Siren, Timer, XCircle } from "lucide-react";
import { useNavigate } from "react-router-dom";
import { HourlyChecks } from "../../components/charts";
import { Card, ErrorBox, Kpi, PageHeader, Spinner } from "../../components/ui";
import { api, setCurrentOrg } from "../../lib/api";
import { ago, bytes, dateTime, duration, mad, ms, pct } from "../../lib/format";
import type { Overview } from "./types";

function Flag({ ok, label }: { ok: boolean; label: string }) {
  return <li className="flex items-center justify-between py-1.5 text-sm"><span>{label}</span>
    {ok ? <span className="inline-flex items-center gap-1 text-[#006c10]"><CheckCircle2 className="size-4" />Configuré</span>
      : <span className="inline-flex items-center gap-1 text-zinc-500"><XCircle className="size-4" />Non configuré</span>}</li>;
}

export default function AdminOverview() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const { data, isLoading, error } = useQuery({ queryKey: ["admin-overview"], queryFn: () => api<Overview>("/api/admin/overview"), refetchInterval: 30_000 });
  if (isLoading) return <Spinner />;
  if (error) return <ErrorBox error={error} />;
  const d = data!, t = d.totals, sch = d.scheduler;
  const failRate = t.checks_24h ? (100 * t.failed_24h) / t.checks_24h : null;
  const open = (id: number) => { setCurrentOrg(id); qc.invalidateQueries(); navigate("/app"); window.location.reload(); };
  const late = sch?.last_round ? Date.now() / 1000 - sch.last_round > sch.every_s * 3 : true;
  return (
    <>
      <PageHeader title="Vue d'ensemble de la plateforme" subtitle={`Mis à jour ${dateTime(d.system.time)}`} />
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-3 xl:grid-cols-6">
        <Kpi label="Clients actifs" value={`${t.active_clients}`} hint={`${t.clients} au total`} icon={<Building2 className="size-4" />} />
        <Kpi label="Revenu mensuel" value={mad(t.mrr_mad)} hint="Selon les plans, hors TVA" icon={<Banknote className="size-4" />} />
        <Kpi label="Services surveillés" value={t.monitors} hint={`dont ${t.journeys} parcours`} icon={<Globe className="size-4" />} />
        <Kpi label="Vérifications 24 h" value={t.checks_24h.toLocaleString("fr-FR")} hint={`${pct(failRate)} d'échecs`} icon={<Activity className="size-4" />} />
        <Kpi label="Temps moyen 24 h" value={ms(t.avg_ms_24h)} icon={<Timer className="size-4" />} />
        <Kpi label="Incidents en cours" value={t.open_incidents} tone={t.open_incidents ? "critical" : "good"} icon={<Siren className="size-4" />} />
      </div>
      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Card title="Vérifications par heure (24 h)" className="xl:col-span-2"><HourlyChecks hourly={d.hourly} /></Card>
        <Card title="Incidents en cours" padded={false}>
          {d.open_incidents.length ? <ul className="divide-y divide-zinc-100">{d.open_incidents.map((i) => (
            <li key={`${i.org_id}-${i.monitor_id}`} className="px-5 py-3 text-sm">
              <div className="flex justify-between gap-2"><button onClick={() => open(i.org_id)} className="font-medium hover:underline">{i.org} · {i.monitor}</button>
                <span className="text-red-700 num">{duration(Date.now() / 1000 - i.started)}</span></div>
              <p className="mt-0.5 truncate text-zinc-500">{i.cause}</p></li>))}</ul>
            : <p className="flex items-center justify-center gap-2 px-5 py-10 text-sm text-[#006c10]"><CheckCircle2 className="size-4" />Aucun incident en cours</p>}
        </Card>
      </div>
      <Card title="Santé des clients" className="mt-4" padded={false}>
        <div className="overflow-x-auto"><table className="w-full text-sm">
          <thead className="border-b border-zinc-100 text-left text-xs text-zinc-500"><tr>
            <th className="px-5 py-3 font-medium">Client</th><th className="px-3 py-3 font-medium">Plan</th><th className="px-3 py-3 text-right font-medium">Services</th>
            <th className="px-3 py-3 text-right font-medium">En panne</th><th className="px-3 py-3 text-right font-medium">Dispo. 24 h</th>
            <th className="px-3 py-3 text-right font-medium">Utilisateurs</th><th className="px-5 py-3 text-right font-medium">Dernière connexion</th></tr></thead>
          <tbody className="divide-y divide-zinc-100">{d.clients.map((c) => (
            <tr key={c.id} className="hover:bg-zinc-50">
              <td className="px-5 py-3"><button onClick={() => open(c.id)} className="font-medium hover:underline">{c.name}</button>{!c.active && <span className="ml-2 rounded bg-zinc-100 px-1.5 py-0.5 text-xs text-zinc-600">suspendu</span>}</td>
              <td className="px-3 py-3 capitalize">{c.plan}</td><td className="px-3 py-3 text-right num">{c.monitors}</td>
              <td className={`px-3 py-3 text-right num ${c.down ? "font-medium text-red-700" : ""}`}>{c.down}</td>
              <td className="px-3 py-3 text-right num">{pct(c.uptime_24h)}</td><td className="px-3 py-3 text-right num">{c.users}</td>
              <td className="px-5 py-3 text-right text-zinc-500">{ago(c.last_login)}</td></tr>))}
            {!d.clients.length && <tr><td colSpan={7} className="px-5 py-8 text-center text-zinc-500">Aucun client. Crée le premier dans « Clients ».</td></tr>}</tbody>
        </table></div>
      </Card>
      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        <Card title={<span className="flex items-center gap-2"><Cpu className="size-4" />Ordonnanceur</span>}
          action={late ? <span className="inline-flex items-center gap-1 text-xs text-amber-700"><AlertTriangle className="size-3.5" />En retard ou arrêté</span>
            : <span className="inline-flex items-center gap-1 text-xs text-[#006c10]"><CheckCircle2 className="size-3.5" />Actif</span>}>
          {sch ? <dl className="grid grid-cols-2 gap-3 text-sm">
            <div><dt className="text-zinc-500">Dernier tour</dt><dd className="font-medium">{ago(sch.last_round)}</dd></div>
            <div><dt className="text-zinc-500">Durée du tour</dt><dd className="font-medium num">{sch.last_duration_s ?? "–"} s</dd></div>
            <div><dt className="text-zinc-500">Vérifications au dernier tour</dt><dd className="font-medium num">{sch.checks_last_round}</dd></div>
            <div><dt className="text-zinc-500">Tours depuis le démarrage</dt><dd className="font-medium num">{sch.rounds}</dd></div>
            <div className="col-span-2"><dt className="text-zinc-500">Erreurs</dt><dd className="font-medium">{sch.errors}{sch.last_error && <span className="ml-2 font-normal text-zinc-500">{sch.last_error}</span>}</dd></div>
          </dl> : <p className="text-sm text-zinc-500">L'ordonnanceur ne tourne pas dans ce processus (lancé avec --no-scheduler).</p>}
        </Card>
        <Card title={<span className="flex items-center gap-2"><Database className="size-4" />Système</span>}>
          <ul className="divide-y divide-zinc-100"><Flag ok={d.system.channels.email} label="Alertes e-mail (SMTP)" /><Flag ok={d.system.channels.whatsapp} label="Alertes WhatsApp" />
            <Flag ok={d.system.channels.github} label="Tests IA (GitHub)" />
            <li className="flex items-center justify-between py-1.5 text-sm"><span>Taille de la base</span><span className="num">{bytes(d.system.db_bytes)}</span></li></ul>
        </Card>
      </div>
    </>
  );
}
