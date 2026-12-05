import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { clsx } from "clsx";
import { ArrowLeft, ChevronDown, ChevronLeft, ChevronRight, Download, ExternalLink, FileText, RotateCcw, Server, Square, Video } from "lucide-react";
import { useEffect, useMemo, useState } from "react";
import Markdown from "react-markdown";
import { Link, useParams } from "react-router-dom";
import { DeviceFrame } from "../../components/phone";
import { RunState, SeverityBadge, elapsed } from "../../components/runs";
import { Button, Card, Empty, ErrorBox, PageHeader, Select, Spinner } from "../../components/ui";
import { api, isStaff, type CampaignInputs, type Job, type PersonaResult, type RunSummary } from "../../lib/api";
import { dateTime } from "../../lib/format";
import { useSession } from "../../lib/session";
import type { Overview } from "../admin/types";

interface RunData { run: RunSummary; jobs: Job[]; results: PersonaResult[]; github_error: string; inputs?: CampaignInputs | null }

const fileUrl = (runId: number, p: PersonaResult, name: string) =>
  `/api/runs/${runId}/file?artifact=${encodeURIComponent(p.artifact)}&persona=${encodeURIComponent(p.persona)}&name=${encodeURIComponent(name)}`;
const kindOf = (p: PersonaResult) => /ipad|tablet|tab /i.test(p.device ?? "") ? "tablet" : "phone";
const PLATFORM = { android: "Android", ios: "iOS", web: "Web" } as const;

function JobRow({ job }: { job: Job }) {
  const [open, setOpen] = useState(job.status === "in_progress");
  const done = job.steps.filter((s) => s.status === "completed").length;
  const current = job.steps.find((s) => s.status === "in_progress");
  return (
    <li className="py-3">
      <button className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
        <ChevronDown className={clsx("size-4 text-zinc-400 transition", !open && "-rotate-90")} />
        <span className="min-w-0 flex-1 text-sm font-medium text-zinc-900">{job.name}</span>
        <span className="flex items-center gap-1 text-xs text-zinc-500"><Server className="size-3.5" />{job.runner || "en attente d'un runner"}</span>
        <span className="w-20 text-right text-xs tabular-nums text-zinc-500">{elapsed(job.started, job.completed)}</span>
        <RunState status={job.status} conclusion={job.conclusion} small />
      </button>
      <div className="ml-7 mt-2 flex items-center gap-3">
        <div className="h-1.5 flex-1 rounded-full bg-zinc-100"><div className="h-1.5 rounded-full bg-[#257de0]" style={{ width: `${job.steps.length ? (100 * done) / job.steps.length : 0}%` }} /></div>
        <span className="w-48 truncate text-xs text-zinc-500">{current ? current.name : `${done}/${job.steps.length} étapes`}</span>
      </div>
      {open && <ol className="ml-7 mt-2 space-y-1">{job.steps.map((s) => (
        <li key={s.number} className="flex items-center gap-2 text-xs"><RunState status={s.status} conclusion={s.conclusion} small />
          <span className="flex-1 text-zinc-700">{s.name}</span><span className="tabular-nums text-zinc-500">{s.started ? elapsed(s.started, s.completed) : ""}</span></li>))}</ol>}
    </li>
  );
}

function PersonaView({ runId, p }: { runId: number; p: PersonaResult }) {
  const [i, setI] = useState(0);
  const [size, setSize] = useState({ width: 360, height: 780 });
  useEffect(() => { setI(0); }, [p.persona, p.artifact]);
  const report = useQuery({ queryKey: ["report", runId, p.artifact, p.persona], enabled: p.report,
    queryFn: async () => { const r = await fetch(fileUrl(runId, p, "report.md"), { credentials: "same-origin" }); if (!r.ok) throw new Error("Rapport illisible"); return r.text(); } });
  const screen = p.screens[i];
  const nn = screen?.replace(".png", "");
  const go = (name: string) => { const k = p.screens.indexOf(`${name.padStart(2, "0")}.png`); if (k >= 0) setI(k); };
  useEffect(() => {
    const key = (e: KeyboardEvent) => { if ((e.target as HTMLElement).tagName === "INPUT") return;
      if (e.key === "ArrowRight") setI((x) => Math.min(p.screens.length - 1, x + 1)); if (e.key === "ArrowLeft") setI((x) => Math.max(0, x - 1)); };
    window.addEventListener("keydown", key); return () => window.removeEventListener("keydown", key);
  }, [p.screens.length]);
  return (
    <div className="grid gap-6 lg:grid-cols-[auto_1fr]">
      <div className="flex flex-col items-center gap-3">
        {screen ? <DeviceFrame kind={kindOf(p)} width={size.width} height={size.height} maxHeight={600} label={`${p.device ?? PLATFORM[p.platform ?? "web"]} · écran ${nn}`}>
          <img src={fileUrl(runId, p, screen)} alt={`Écran ${nn} de ${p.persona}`} className="size-full object-contain"
            onLoad={(e) => { const im = e.currentTarget; if (im.naturalWidth) setSize({ width: im.naturalWidth, height: im.naturalHeight }); }} />
        </DeviceFrame> : <Empty icon={<Video className="size-6" />} title="Aucun écran" />}
        {p.screens.length > 0 && <div className="flex items-center gap-2">
          <button className="rounded-md p-1.5 ring-1 ring-zinc-200 hover:bg-zinc-50 disabled:opacity-40" disabled={i === 0} onClick={() => setI(i - 1)} aria-label="Écran précédent"><ChevronLeft className="size-4" /></button>
          <span className="w-20 text-center text-sm tabular-nums text-zinc-600">{i + 1} / {p.screens.length}</span>
          <button className="rounded-md p-1.5 ring-1 ring-zinc-200 hover:bg-zinc-50 disabled:opacity-40" disabled={i === p.screens.length - 1} onClick={() => setI(i + 1)} aria-label="Écran suivant"><ChevronRight className="size-4" /></button>
        </div>}
        <div className="flex max-w-[26rem] flex-wrap justify-center gap-1">{p.screens.map((s, k) => (
          <button key={s} onClick={() => setI(k)} aria-label={`Écran ${s.replace(".png", "")}`}
            className={clsx("h-12 w-7 overflow-hidden rounded ring-1", k === i ? "ring-2 ring-brand-500" : "ring-zinc-200 opacity-70 hover:opacity-100")}>
            <img src={fileUrl(runId, p, s)} alt="" loading="lazy" className="size-full object-cover object-top" /></button>))}</div>
        {p.videos.map((v) => <a key={v} href={fileUrl(runId, p, v)} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-sm text-brand-700 hover:underline"><Video className="size-4" />Vidéo de l'écran</a>)}
      </div>
      <div className="min-w-0 space-y-5">
        <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-zinc-600">
          <span className="text-2xl font-semibold tabular-nums text-zinc-900">{p.score !== null ? `${p.score.toLocaleString("fr-FR")}/10` : "–"}</span>
          <span>{p.platform ? PLATFORM[p.platform] : ""} · {p.device} · {p.locale}</span>
          {p.goal && <span className="w-full text-zinc-500">Objectif : {p.goal}</span>}
        </div>
        <div>
          <h3 className="mb-2 text-sm font-semibold text-zinc-900">Problèmes trouvés ({p.issues.length})</h3>
          {!p.issues.length ? <p className="text-sm text-zinc-500">Aucun problème signalé.</p> :
            <ul className="divide-y divide-zinc-100 rounded-lg ring-1 ring-zinc-200">{p.issues.map((is, k) => (
              <li key={k} className="flex flex-wrap items-start gap-x-3 gap-y-1 px-3 py-2.5 text-sm">
                <SeverityBadge severity={is.severity} /><span className="min-w-0 flex-1 text-zinc-900">{is.title}{is.screen && <span className="text-zinc-500"> · {is.screen}</span>}</span>
                <span className="flex gap-1">{is.screens.map((s) => <button key={s} onClick={() => go(s)} className={clsx("rounded px-1.5 py-0.5 font-mono text-xs ring-1",
                  nn === s.padStart(2, "0") ? "bg-brand-50 ring-brand-500" : "ring-zinc-200 hover:bg-zinc-50")}>{s}</button>)}</span>
              </li>))}</ul>}
        </div>
        {p.report && <details className="rounded-lg ring-1 ring-zinc-200" open>
          <summary className="flex cursor-pointer items-center gap-2 px-3 py-2 text-sm font-semibold text-zinc-900"><FileText className="size-4" />Rapport du persona
            <a href={fileUrl(runId, p, "report.md")} download={`${p.persona}-rapport.md`} className="ml-auto text-zinc-400 hover:text-zinc-700" aria-label="Télécharger le rapport" onClick={(e) => e.stopPropagation()}><Download className="size-4" /></a></summary>
          <div className="prose-report max-h-[32rem] overflow-y-auto border-t border-zinc-100 px-4 py-3 text-sm">
            {report.isLoading ? <Spinner /> : report.error ? <ErrorBox error={report.error} /> : <Markdown>{report.data ?? ""}</Markdown>}</div>
        </details>}
      </div>
    </div>
  );
}

export default function RunDetail() {
  const { id } = useParams();
  const runId = Number(id);
  const { me } = useSession();
  const staff = isStaff(me?.role);
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["run", runId], queryFn: () => api<RunData>(`/api/runs/${runId}`),
    refetchInterval: (query) => query.state.data?.run.status && query.state.data.run.status !== "completed" ? 10_000 : false });
  const orgs = useQuery({ queryKey: ["admin-overview"], enabled: staff, queryFn: () => api<Overview>("/api/admin/overview") });
  const refresh = () => { qc.invalidateQueries({ queryKey: ["run", runId] }); qc.invalidateQueries({ queryKey: ["runs"] }); qc.invalidateQueries({ queryKey: ["runs-stats"] }); };
  const act = useMutation({ mutationFn: (what: "collect" | "cancel" | "rerun") => api(`/api/runs/${runId}/${what}`, { method: "POST" }), onSuccess: refresh });
  const assign = useMutation({ mutationFn: (org: string) => api(`/api/runs/${runId}/org`, { method: "PUT", body: { org_id: org ? Number(org) : null } }), onSuccess: refresh });
  const [persona, setPersona] = useState<string | null>(null);
  const results = useMemo(() => q.data?.results ?? [], [q.data]);
  const selected = results.find((p) => `${p.artifact}/${p.persona}` === persona) ?? results[0];
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const { run, jobs } = q.data!;
  const active = run.status && run.status !== "completed";
  return (
    <>
      <Link to={staff ? "/admin/runs" : "/app/tests"} className="mb-4 inline-flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-800"><ArrowLeft className="size-4" />Toutes les campagnes</Link>
      <PageHeader title={<span className="flex flex-wrap items-center gap-3">{run.title || "Agent testers"} <span className="text-base font-normal text-zinc-400">#{run.run_id}</span><RunState status={run.status} conclusion={run.conclusion} /></span>}
        subtitle={<>{dateTime(run.created)}{staff && ` · ${run.org ?? "test interne"}`}{run.collected && ` · résultats récupérés le ${dateTime(run.collected)}`}</>}
        actions={staff && <>
          {run.url && <a href={run.url} target="_blank" rel="noreferrer"><Button variant="secondary"><ExternalLink className="size-4" />GitHub</Button></a>}
          {active && <Button variant="danger" loading={act.isPending && act.variables === "cancel"} onClick={() => act.mutate("cancel")}><Square className="size-4" />Arrêter</Button>}
          {!active && run.conclusion && run.conclusion !== "success" && <Button variant="secondary" loading={act.isPending && act.variables === "rerun"} onClick={() => act.mutate("rerun")}><RotateCcw className="size-4" />Relancer les échecs</Button>}
          {!active && <Button loading={act.isPending && act.variables === "collect"} onClick={() => act.mutate("collect")}><Download className="size-4" />{run.collected ? "Récupérer à nouveau" : "Récupérer les résultats"}</Button>}
        </>} />
      <div className="space-y-6">
        <ErrorBox error={act.error || assign.error} />
        {q.data!.github_error && <div className="rounded-lg bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-amber-200">{q.data!.github_error}</div>}
        {staff && <div className="grid gap-6 lg:grid-cols-3">
          <Card title="Runners et étapes" className="lg:col-span-2">
            {!jobs.length ? <p className="text-sm text-zinc-500">Aucun job pour l'instant.</p> : <ul className="divide-y divide-zinc-100">{jobs.map((j) => <JobRow key={j.id} job={j} />)}</ul>}
          </Card>
          <Card title="Campagne">
            <dl className="space-y-3 text-sm">
              {q.data!.inputs && (["android", "ios", "web"] as const).map((p) => { const v = q.data!.inputs![`${p}_personas`]; return v && v !== "none" ?
                <div key={p}><dt className="text-xs uppercase tracking-wide text-zinc-500">{PLATFORM[p]}</dt><dd className="text-zinc-800">{v.split(",").join(", ")}</dd></div> : null; })}
              {q.data!.inputs?.web_url && <div><dt className="text-xs uppercase tracking-wide text-zinc-500">Adresse</dt><dd className="break-all">{q.data!.inputs.web_url}</dd></div>}
              {q.data!.inputs?.brief && <div><dt className="text-xs uppercase tracking-wide text-zinc-500">Brief</dt><dd className="font-mono text-xs">{q.data!.inputs.brief}</dd></div>}
              <div><dt className="mb-1 text-xs uppercase tracking-wide text-zinc-500">Visible par le client</dt>
                <dd><Select value={run.org_id ?? ""} onChange={(e) => assign.mutate(e.target.value)} aria-label="Client">
                  <option value="">Aucun (interne)</option>{orgs.data?.clients.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</Select></dd></div>
            </dl>
          </Card>
        </div>}
        {!results.length ? <Card><Empty icon={<FileText className="size-6" />} title={active ? "La campagne tourne encore" : "Résultats pas encore récupérés"}>
          {staff ? (active ? "Les écrans et rapports seront disponibles à la fin des jobs." : "Clique sur « Récupérer les résultats » pour télécharger et déchiffrer les écrans et rapports.") : "Les résultats apparaîtront ici dès qu'ils seront partagés."}</Empty></Card> : <>
          <div className="flex gap-2 overflow-x-auto pb-1">{results.map((p) => {
            const key = `${p.artifact}/${p.persona}`, on = selected === p;
            const worst = p.issues.find((x) => x.severity === "blocker") ? "blocker" : p.issues.find((x) => x.severity === "major") ? "major" : null;
            return <button key={key} onClick={() => setPersona(key)} className={clsx("min-w-40 rounded-xl px-4 py-3 text-left ring-1 transition", on ? "bg-white ring-2 ring-brand-500 shadow-sm" : "bg-white/60 ring-zinc-200 hover:bg-white")}>
              <div className="flex items-center justify-between gap-2"><span className="font-medium capitalize text-zinc-900">{p.persona}</span><span className="text-sm font-semibold tabular-nums">{p.score ?? "–"}<span className="font-normal text-zinc-400">/10</span></span></div>
              <div className="mt-0.5 truncate text-xs text-zinc-500">{p.platform ? PLATFORM[p.platform] : ""} · {p.device}</div>
              <div className="mt-1.5 flex items-center gap-2 text-xs text-zinc-600">{p.issues.length} problème{p.issues.length > 1 ? "s" : ""}{worst && <SeverityBadge severity={worst} />}</div>
            </button>;
          })}</div>
          {selected && <Card><PersonaView runId={runId} p={selected} /></Card>}
        </>}
      </div>
    </>
  );
}
