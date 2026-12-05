import { useQuery } from "@tanstack/react-query";
import { clsx } from "clsx";
import { Activity, Gauge, Globe, Plus, Route, Search, Siren, Timer } from "lucide-react";
import { useMemo, useState } from "react";
import { Link } from "react-router-dom";
import { Sparkline } from "../components/charts";
import { Button, Empty, ErrorBox, Kpi, PageHeader, Segmented, Spinner, StatusBadge } from "../components/ui";
import { scoped, type Monitor, type Series } from "../lib/api";
import { ago, ms, pct } from "../lib/format";
import { useSession } from "../lib/session";

interface List { org: { id: number; name: string; plan: string; slug: string; status_page_public: boolean }; monitors: Monitor[] }

function MonitorCard({ m }: { m: Monitor }) {
  const series = useQuery({ queryKey: ["series", m.id, 24], queryFn: () => scoped<Series>(`/api/monitors/${m.id}/series?hours=24`), refetchInterval: 60_000 });
  return (
    <Link to={`/app/monitors/${m.id}`} className={clsx("group block rounded-xl bg-white p-4 ring-1 shadow-sm transition hover:-translate-y-0.5 hover:shadow-md",
      m.state === "down" ? "ring-red-300" : "ring-zinc-200/80")}>
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">{m.type === "journey" ? <Route className="size-4 text-zinc-400" /> : <Globe className="size-4 text-zinc-400" />}
            <h3 className="truncate font-medium group-hover:text-brand-700">{m.name}</h3></div>
          <p className="mt-0.5 truncate text-xs text-zinc-500">{m.url}</p>
        </div>
        <StatusBadge state={m.state} />
      </div>
      <div className="mt-3"><Sparkline points={series.data?.points ?? []} /></div>
      <dl className="mt-3 grid grid-cols-3 gap-2 text-xs">
        <div><dt className="text-zinc-500">Dispo. 24 h</dt><dd className="num font-medium">{pct(m.uptime["24h"])}</dd></div>
        <div><dt className="text-zinc-500">Temps moyen</dt><dd className="num font-medium">{ms(m.stats_24h.avg_ms)}</dd></div>
        <div><dt className="text-zinc-500">Vérifié</dt><dd className="font-medium">{ago(m.last?.ts)}</dd></div>
      </dl>
      {m.state === "down" && m.incident && <p className="mt-3 truncate rounded-md bg-red-50 px-2 py-1 text-xs text-red-800">{m.incident.cause}</p>}
    </Link>
  );
}

export default function Dashboard() {
  const { me } = useSession();
  const { data, isLoading, error } = useQuery({ queryKey: ["monitors"], queryFn: () => scoped<List>("/api/monitors"), refetchInterval: 30_000 });
  const [q, setQ] = useState("");
  const [filter, setFilter] = useState<"all" | "problems" | "journey">("all");
  const list = useMemo(() => (data?.monitors ?? []).filter((m) =>
    (filter === "all" || (filter === "problems" ? ["down", "degraded"].includes(m.state) : m.type === "journey")) &&
    (m.name + m.url).toLowerCase().includes(q.toLowerCase())), [data, q, filter]);
  if (isLoading) return <Spinner />;
  if (error) return <ErrorBox error={error} />;
  const ms_ = data!.monitors;
  const up = ms_.filter((m) => m.state === "up").length, down = ms_.filter((m) => m.state === "down").length;
  const u30 = ms_.map((m) => m.uptime["30d"]).filter((v): v is number => v !== null);
  const avg = ms_.map((m) => m.stats_24h.avg_ms).filter((v): v is number => v !== null);
  const canEdit = me?.role !== "member";
  return (
    <>
      <PageHeader title={data!.org.name} subtitle={`Plan ${data!.org.plan} · ${ms_.length} service(s) surveillé(s)`}
        actions={canEdit && <Link to="/app/monitors/new"><Button><Plus className="size-4" />Ajouter un service</Button></Link>} />
      <div className="mb-6 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Kpi label="Services opérationnels" value={`${up} / ${ms_.length}`} icon={<Activity className="size-4" />} tone={down ? undefined : "good"} />
        <Kpi label="Incidents en cours" value={down} icon={<Siren className="size-4" />} tone={down ? "critical" : "good"} hint={down ? "Voir les services en rouge" : "Tout va bien"} />
        <Kpi label="Disponibilité 30 j" value={pct(u30.length ? u30.reduce((a, b) => a + b, 0) / u30.length : null)} icon={<Gauge className="size-4" />} hint="Moyenne des services" />
        <Kpi label="Temps de réponse 24 h" value={ms(avg.length ? avg.reduce((a, b) => a + b, 0) / avg.length : null)} icon={<Timer className="size-4" />} hint="Moyenne des services" />
      </div>
      {ms_.length === 0 ? (
        <Empty icon={<Globe className="size-6" />} title="Aucun service surveillé">
          Ajoute l'adresse d'un site ou un parcours (connexion, paiement) : il sera vérifié automatiquement et tu seras alerté en cas de panne.
          {canEdit && <div className="mt-4"><Link to="/app/monitors/new"><Button><Plus className="size-4" />Ajouter un service</Button></Link></div>}
        </Empty>
      ) : (
        <>
          <div className="mb-4 flex flex-wrap items-center gap-3">
            <div className="relative"><Search className="pointer-events-none absolute left-2.5 top-2.5 size-4 text-zinc-400" />
              <input value={q} onChange={(e) => setQ(e.target.value)} placeholder="Rechercher" aria-label="Rechercher un service"
                className="rounded-lg border-0 bg-white py-2 pl-8 pr-3 text-sm ring-1 ring-zinc-200 focus:ring-2 focus:ring-brand-500 outline-none" /></div>
            <Segmented value={filter} onChange={setFilter} options={[{ value: "all", label: "Tous" }, { value: "problems", label: "Problèmes" }, { value: "journey", label: "Scénarios" }]} />
          </div>
          <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">{list.map((m) => <MonitorCard key={m.id} m={m} />)}</div>
          {list.length === 0 && <p className="py-10 text-center text-sm text-zinc-500">Aucun service ne correspond.</p>}
        </>
      )}
    </>
  );
}
