import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Camera, Pause, Pencil, Play, RefreshCw, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { ResponseChart, StepsChart, UptimeBars } from "../components/charts";
import { ScenarioPlayer } from "../components/phone";
import { Button, Card, ErrorBox, Kpi, Modal, PageHeader, Segmented, Spinner, StatusBadge } from "../components/ui";
import { scoped, type Monitor, type PlayResult, type Series } from "../lib/api";
import { ago, dateTime, duration, ms, pct } from "../lib/format";
import { useSession } from "../lib/session";

const RANGES = [{ value: 24, label: "24 h" }, { value: 168, label: "7 j" }, { value: 720, label: "30 j" }, { value: 2160, label: "90 j" }];

export default function MonitorDetail() {
  const { id } = useParams();
  const { me } = useSession();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [hours, setHours] = useState(24);
  const [confirm, setConfirm] = useState(false);
  const [shot, setShot] = useState<string | null>(null);
  const m = useQuery({ queryKey: ["monitor", id], queryFn: () => scoped<Monitor>(`/api/monitors/${id}`), refetchInterval: 30_000 });
  const s = useQuery({ queryKey: ["series", Number(id), hours], queryFn: () => scoped<Series>(`/api/monitors/${id}/series?hours=${hours}`), refetchInterval: 60_000 });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["monitor", id] }); qc.invalidateQueries({ queryKey: ["series"] }); qc.invalidateQueries({ queryKey: ["monitors"] }); };
  const [player, setPlayer] = useState<PlayResult | null>(null);
  const run = useMutation({ mutationFn: () => scoped<{ result: PlayResult }>(`/api/monitors/${id}/run?shots=1`, "POST"),
    onSuccess: (r) => { refresh(); if (r.result.shots) setPlayer(r.result); } });
  const pause = useMutation({ mutationFn: (paused: boolean) => scoped(`/api/monitors/${id}`, "PUT", { ...m.data, journey: m.data?.journey, paused }), onSuccess: refresh });
  const del = useMutation({ mutationFn: () => scoped(`/api/monitors/${id}`, "DELETE"), onSuccess: () => { qc.invalidateQueries(); navigate("/app"); } });
  const capture = useMutation({ mutationFn: () => scoped<{ png: string }>(`/api/monitors/${id}/capture`), onSuccess: (r) => setShot(r.png) });

  const playerModal = <Modal open={!!player} xl title="Vérification écran par écran" onClose={() => setPlayer(null)}>{player && <ScenarioPlayer result={player} />}</Modal>;
  if (m.isLoading) return <Spinner />;
  if (m.error) return <ErrorBox error={m.error} />;
  const mon = m.data!;
  const canEdit = me?.role !== "member";
  const lastSteps = mon.recent?.find((c) => c.steps)?.steps;
  const st = s.data?.stats;
  return (
    <>
      {playerModal}
      <Link to="/app" className="mb-4 inline-flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-800"><ArrowLeft className="size-4" />Tableau de bord</Link>
      <PageHeader title={<span className="flex items-center gap-3">{mon.name}<StatusBadge state={mon.state} /></span>}
        subtitle={<>{mon.type === "journey" ? `Scénario${mon.journey?.device ? ` sur ${mon.journey.device}` : ""}` : "Site web"} · <a href={mon.url} target="_blank" rel="noreferrer" className="underline decoration-zinc-300 hover:text-zinc-800">{mon.url}</a> · toutes les {mon.interval_minutes} min · vérifié {ago(mon.last?.ts)}</>}
        actions={<>
          <Button variant="secondary" onClick={() => run.mutate()} loading={run.isPending}><RefreshCw className="size-4" />Vérifier maintenant</Button>
          {canEdit && <>
            <Button variant="secondary" onClick={() => pause.mutate(!mon.paused)} loading={pause.isPending}>{mon.paused ? <><Play className="size-4" />Reprendre</> : <><Pause className="size-4" />Pause</>}</Button>
            <Link to={`/app/monitors/${mon.id}/edit`}><Button variant="secondary"><Pencil className="size-4" />Modifier</Button></Link>
            <Button variant="danger" onClick={() => setConfirm(true)}><Trash2 className="size-4" /></Button>
          </>}
        </>} />
      <div className="space-y-3">
        <ErrorBox error={run.error || pause.error} />
        {run.data && <div role="status" className={`rounded-lg px-3 py-2 text-sm ring-1 ${run.data.result.ok ? "bg-green-50 text-[#006c10] ring-green-200" : "bg-red-50 text-red-800 ring-red-200"}`}>
          {run.data.result.ok ? `Vérification réussie en ${ms(run.data.result.ms)}.` : `Échec : ${run.data.result.error}`}
          {run.data.result.shots && <button className="ml-2 font-medium underline" onClick={() => setPlayer(run.data!.result)}>Voir écran par écran</button>}</div>}
        {mon.state === "down" && mon.incident && <div className="rounded-lg bg-red-50 px-4 py-3 text-sm text-red-900 ring-1 ring-red-200">
          <strong>Panne en cours</strong> depuis {dateTime(mon.incident.started)} ({duration(Date.now() / 1000 - mon.incident.started)}) : {mon.incident.cause}</div>}
      </div>

      <div className="mt-6 flex items-center justify-between gap-3">
        <h2 className="text-sm font-medium text-zinc-500">Période</h2>
        <Segmented value={hours} onChange={setHours} options={RANGES} />
      </div>
      <div className="mt-3 grid grid-cols-2 gap-4 lg:grid-cols-4">
        <Kpi label="Disponibilité" value={pct(st?.uptime)} hint={st ? `${st.passed} / ${st.checks} vérifications réussies` : undefined} tone={st?.uptime == null ? undefined : st.uptime >= 99.5 ? "good" : st.uptime >= 95 ? "warning" : "critical"} />
        <Kpi label="Temps moyen" value={ms(st?.avg_ms)} />
        <Kpi label="p95" value={ms(st?.p95_ms)} hint="95 % des réponses plus rapides" />
        <Kpi label={mon.type === "http" ? "Certificat SSL" : "Dernière durée"} value={mon.type === "http" ? (mon.last?.ssl_days != null ? `${Math.floor(mon.last.ssl_days)} j` : "–") : ms(mon.last?.ms)}
          hint={mon.type === "http" ? "avant expiration" : "parcours complet"} tone={mon.type === "http" && mon.last?.ssl_days != null && mon.last.ssl_days < mon.ssl_warn_days ? "warning" : undefined} />
      </div>
      <Card title="Temps de réponse" className="mt-4">{s.data ? <ResponseChart points={s.data.points} hours={hours} /> : <Spinner />}</Card>
      <Card title="Disponibilité par jour (90 jours)" className="mt-4">{s.data && <UptimeBars days={s.data.days} />}</Card>

      <div className="mt-4 grid gap-4 lg:grid-cols-2">
        {lastSteps && <Card title="Étapes du dernier parcours" action={mon.has_capture && <Button size="sm" variant="ghost" onClick={() => capture.mutate()}><Camera className="size-4" />Capture du dernier échec</Button>}>
          <StepsChart steps={lastSteps} /></Card>}
        <Card title="Incidents (90 jours)" padded={false}>
          {mon.incidents?.length ? <ul className="divide-y divide-zinc-100">{mon.incidents.map((i) => (
            <li key={i.id} className="px-5 py-3 text-sm">
              <div className="flex justify-between gap-3"><span className="font-medium">{dateTime(i.started)}</span>
                <span className={i.ended ? "text-zinc-500" : "font-medium text-red-700"}>{i.ended ? duration(i.ended - i.started) : "en cours"}</span></div>
              <p className="mt-0.5 text-zinc-500">{i.cause}</p></li>))}</ul>
            : <p className="px-5 py-8 text-center text-sm text-zinc-500">Aucun incident sur 90 jours.</p>}
        </Card>
        <Card title="Dernières vérifications" padded={false} className={lastSteps ? "lg:col-span-2" : ""}>
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead className="text-left text-xs text-zinc-500"><tr><th className="px-5 py-2 font-medium">Heure</th><th className="px-3 py-2 font-medium">Résultat</th><th className="px-3 py-2 text-right font-medium">Code</th><th className="px-5 py-2 text-right font-medium">Temps</th></tr></thead>
            <tbody className="divide-y divide-zinc-100">{mon.recent?.map((c) => (
              <tr key={c.id}><td className="px-5 py-2 num">{dateTime(c.ts)}</td>
                <td className="px-3 py-2">{c.ok ? <span className="text-[#006c10]">✓ Réussie</span> : <span className="text-red-700">✕ {c.error}</span>}</td>
                <td className="px-3 py-2 text-right num">{c.status ?? "–"}</td><td className="px-5 py-2 text-right num">{ms(c.ms)}</td></tr>))}</tbody>
          </table></div>
        </Card>
      </div>
      <Modal open={confirm} title="Supprimer ce service ?" onClose={() => setConfirm(false)}>
        <p className="text-sm text-zinc-600">« {mon.name} » ne sera plus surveillé et tout son historique sera effacé. Cette action est définitive.</p>
        <ErrorBox error={del.error} />
        <div className="mt-5 flex justify-end gap-2"><Button variant="secondary" onClick={() => setConfirm(false)}>Annuler</Button>
          <Button variant="danger" onClick={() => del.mutate()} loading={del.isPending}>Supprimer</Button></div>
      </Modal>
      <Modal open={!!shot} title="Capture du dernier échec" onClose={() => setShot(null)} wide>
        {shot && <img src={`data:image/png;base64,${shot}`} alt="Écran au moment de l'échec" className="mx-auto max-h-[70vh] rounded-lg ring-1 ring-zinc-200" />}
      </Modal>
    </>
  );
}
