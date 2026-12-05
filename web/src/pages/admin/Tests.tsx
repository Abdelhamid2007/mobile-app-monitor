import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, Clock, ExternalLink, FlaskConical, Globe, Loader2, Play, Smartphone, XCircle } from "lucide-react";
import { useState } from "react";
import { Button, Card, Empty, ErrorBox, Field, Input, PageHeader, Select, Spinner } from "../../components/ui";
import { api } from "../../lib/api";
import { ago, dateTime } from "../../lib/format";
import type { Overview } from "./types";

interface Persona { id: string; platform: "android" | "ios" | "web"; locale: string; device: string; goal: string }
interface Run { id: number; status: string; conclusion: string | null; created: string; url: string; title: string }
interface Launched { id: number; ts: number; org: string | null; inputs: Record<string, string> }
interface TestsData { personas: Persona[]; launched: Launched[]; runs: Run[]; github_error: string; repo: string }

const PLATFORMS = [
  { key: "android", label: "Android", Icon: Smartphone },
  { key: "ios", label: "iOS", Icon: Smartphone },
  { key: "web", label: "Web", Icon: Globe },
] as const;
const BRIEFS = [
  { value: "AGENT_BRIEF.md", label: "Brief standard (anglais)" },
  { value: "briefs/fr.md", label: "Brief en français (marché marocain)" },
  { value: "briefs/improve.md", label: "Idées d'amélioration" },
];

function RunStatus({ run }: { run: Run }) {
  if (run.status !== "completed") return <span className="inline-flex items-center gap-1 text-sm text-zinc-600"><Loader2 className="size-4 animate-spin" />{run.status === "queued" ? "En file" : "En cours"}</span>;
  if (run.conclusion === "success") return <span className="inline-flex items-center gap-1 text-sm text-[#0a7d1c]"><CheckCircle2 className="size-4" />Réussi</span>;
  return <span className="inline-flex items-center gap-1 text-sm text-[#b42d2e]"><XCircle className="size-4" />{run.conclusion === "cancelled" ? "Annulé" : "Échoué"}</span>;
}

export default function AdminTests() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-tests"], queryFn: () => api<TestsData>("/api/admin/tests"), refetchInterval: 20_000 });
  const orgs = useQuery({ queryKey: ["admin-overview"], queryFn: () => api<Overview>("/api/admin/overview") });
  const [chosen, setChosen] = useState<Record<string, string[]>>({ android: [], ios: [], web: [] });
  const [form, setForm] = useState({ brief: "briefs/fr.md", web_url: "", source_repo: "", app_id: "", org_id: "" });
  const start = useMutation({
    mutationFn: () => api("/api/admin/tests", { method: "POST", body: { ...chosen, ...form, org_id: form.org_id ? Number(form.org_id) : null } }),
    onSuccess: () => { setChosen({ android: [], ios: [], web: [] }); qc.invalidateQueries({ queryKey: ["admin-tests"] }); },
  });
  const toggle = (platform: string, id: string) => setChosen((c) => ({ ...c, [platform]: c[platform].includes(id) ? c[platform].filter((x) => x !== id) : [...c[platform], id] }));
  const count = chosen.android.length + chosen.ios.length + chosen.web.length;

  return (
    <>
      <PageHeader title="Tests IA" subtitle={<>Lance des testeurs IA (personas) sur une application et suis les exécutions sur GitHub{q.data ? <> · <span className="font-mono">{q.data.repo}</span></> : null}.</>} />
      {q.isLoading ? <Spinner /> : <>
        {q.data?.github_error && <div className="mb-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-amber-200">{q.data.github_error} Les lancements sont désactivés tant que le jeton n'est pas configuré.</div>}
        <div className="grid gap-6 xl:grid-cols-5">
          <Card title="Nouvelle campagne" className="xl:col-span-3">
            <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); start.mutate(); }}>
              {PLATFORMS.map(({ key, label, Icon }) => {
                const list = q.data?.personas.filter((p) => p.platform === key) ?? [];
                if (!list.length) return null;
                return (
                  <fieldset key={key}>
                    <legend className="flex items-center gap-2 text-sm font-medium text-zinc-800"><Icon className="size-4 text-zinc-400" />{label}
                      <button type="button" className="ml-2 text-xs font-normal text-brand-700 hover:underline" onClick={() => setChosen((c) => ({ ...c, [key]: c[key].length === list.length ? [] : list.map((p) => p.id) }))}>
                        {chosen[key].length === list.length ? "Aucun" : "Tous"}</button></legend>
                    <div className="mt-2 grid gap-2 sm:grid-cols-2">{list.map((p) => {
                      const on = chosen[key].includes(p.id);
                      return (
                        <label key={p.id} className={`flex cursor-pointer gap-3 rounded-lg p-3 text-sm ring-1 transition ${on ? "bg-brand-50 ring-brand-500" : "ring-zinc-200 hover:bg-zinc-50"}`}>
                          <input type="checkbox" className="mt-0.5 accent-brand-700" checked={on} onChange={() => toggle(key, p.id)} />
                          <span className="min-w-0"><span className="font-medium capitalize text-zinc-900">{p.id}</span> <span className="text-xs text-zinc-500">{p.locale} · {p.device}</span>
                            <span className="mt-0.5 line-clamp-2 block text-xs text-zinc-600">{p.goal}</span></span>
                        </label>);
                    })}</div>
                  </fieldset>);
              })}
              <div className="grid gap-4 sm:grid-cols-2">
                <Field label="Brief"><Select value={form.brief} onChange={(e) => setForm({ ...form, brief: e.target.value })}>{BRIEFS.map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}</Select></Field>
                <Field label="Client concerné" hint="Pour retrouver la campagne, facultatif."><Select value={form.org_id} onChange={(e) => setForm({ ...form, org_id: e.target.value })}>
                  <option value="">Aucun</option>{orgs.data?.clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}</Select></Field>
                <Field label="Adresse web" hint="Obligatoire pour les personas web."><Input type="url" placeholder="https://app.exemple.ma" value={form.web_url} onChange={(e) => setForm({ ...form, web_url: e.target.value })} /></Field>
                <Field label="Dépôt source" hint="owner/nom, si l'app doit être compilée."><Input placeholder="owner/app" value={form.source_repo} onChange={(e) => setForm({ ...form, source_repo: e.target.value })} /></Field>
                <Field label="Identifiant de l'app" hint="Ex. ma.banque.mobile"><Input value={form.app_id} onChange={(e) => setForm({ ...form, app_id: e.target.value })} /></Field>
              </div>
              <ErrorBox error={start.error} />
              {start.isSuccess && <p className="text-sm text-[#0a7d1c]">Campagne lancée. L'exécution apparaît à droite dans quelques secondes.</p>}
              <div className="flex items-center justify-end gap-3"><span className="text-sm text-zinc-500">{count} persona{count > 1 ? "s" : ""}</span>
                <Button type="submit" disabled={!count || !!q.data?.github_error} loading={start.isPending}><Play className="size-4" />Lancer</Button></div>
            </form>
          </Card>
          <div className="space-y-6 xl:col-span-2">
            <Card title="Exécutions GitHub" padded={false}>
              {!q.data?.runs.length ? <div className="p-5"><Empty icon={<FlaskConical className="size-6" />} title="Aucune exécution">Les campagnes lancées apparaissent ici.</Empty></div> :
                <ul className="divide-y divide-zinc-100">{q.data.runs.map((r) => (
                  <li key={r.id} className="flex items-center gap-3 px-5 py-3"><div className="min-w-0 flex-1"><div className="truncate text-sm text-zinc-900">{r.title}</div>
                    <div className="flex items-center gap-1 text-xs text-zinc-500"><Clock className="size-3" />{ago(Date.parse(r.created) / 1000)}</div></div>
                    <RunStatus run={r} /><a href={r.url} target="_blank" rel="noreferrer" className="text-zinc-400 hover:text-zinc-700" aria-label="Ouvrir sur GitHub"><ExternalLink className="size-4" /></a></li>))}</ul>}
            </Card>
            <Card title="Historique des lancements" padded={false}>
              {!q.data?.launched.length ? <p className="p-5 text-sm text-zinc-500">Aucun lancement depuis cette application.</p> :
                <ul className="divide-y divide-zinc-100 text-sm">{q.data.launched.map((t) => (
                  <li key={t.id} className="px-5 py-3"><div className="flex justify-between gap-2"><span className="font-medium text-zinc-900">{t.org ?? "Sans client"}</span><span className="text-xs text-zinc-500">{dateTime(t.ts)}</span></div>
                    <div className="mt-1 text-xs text-zinc-600">{["android", "ios", "web"].map((p) => t.inputs[`${p}_personas`] && t.inputs[`${p}_personas`] !== "none" ? `${p} : ${t.inputs[`${p}_personas`]}` : null).filter(Boolean).join(" · ")}</div></li>))}</ul>}
            </Card>
          </div>
        </div>
      </>}
    </>
  );
}
