import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Copy, Download, FileSignature, Gauge, KeyRound, Play, Plus, Save, Trash2, X } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router-dom";
import { ResultBadge } from "../../components/logic";
import { WEEKDAYS } from "../../components/ScheduleFields";
import { Button, Card, ErrorBox, Field, Input, Kpi, Modal, PageHeader, Segmented, Select, Spinner, TextArea } from "../../components/ui";
import { currentOrg, isStaff, scoped } from "../../lib/api";
import { ago, dateTime } from "../../lib/format";
import { PLATFORM_LABEL, type Suite, type TestId, type TestMeta, type Trigger } from "../../lib/logic";
import { useSession } from "../../lib/session";
import { EnvBadge, useCatalog } from "./Suites";

type Tab = "rapport" | "lancer" | "planning" | "accords" | "profil" | "charge";
const TABS: { value: Tab; label: string }[] = [
  { value: "rapport", label: "Rapport" }, { value: "lancer", label: "Lancer" }, { value: "planning", label: "Planning" },
  { value: "accords", label: "Accords" }, { value: "profil", label: "Profil" }, { value: "charge", label: "Charge" }];

const TRIGGER_SHORT: Record<Trigger, string> = { manual: "À la demande", release: "Release", weekly: "Hebdo", peak: "Avant pic", continuous: "Continu" };

function useSuite(id: string) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["logic-suite", id], queryFn: () => scoped<Suite>(`/api/logic/suites/${id}`),
    refetchInterval: (query) => query.state.data?.runs?.some((r) => r.status === "queued" || r.status === "running") ? 3000 : 30_000 });
  const set = (s: Suite) => { qc.setQueryData(["logic-suite", id], s); qc.invalidateQueries({ queryKey: ["logic-suites"] }); };
  return { q, set };
}

// What the server will do with each test (logictests/policy.py), shown before launching
function planFor(t: TestMeta, s: Suite): { mode: string; why?: string } {
  if (t.kind === "write") {
    if (s.environment !== "staging") return { mode: "non joué", why: "jamais sur la production" };
    if (!s.consent) return { mode: "non joué", why: "accord écrit manquant" };
    return { mode: "complet" };
  }
  return { mode: s.environment === "staging" && s.consent ? "complet" : "lecture seule" };
}

function Report({ s, tests }: { s: Suite; tests: TestMeta[] }) {
  return <>
    <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{tests.filter((t) => s.tests.includes(t.id)).map((t) => {
      const l = s.latest?.[t.id];
      return <div key={t.id} className="rounded-xl bg-white p-4 ring-1 ring-zinc-200/80 shadow-sm">
        <div className="flex items-center justify-between gap-2"><span className="font-medium">{t.label}</span>{l ? <ResultBadge status={l.status} /> : <span className="text-xs text-zinc-500">jamais joué</span>}</div>
        {l && <><p className="mt-1 text-sm text-zinc-600">{l.summary}</p>
          <Link to={`/app/logic/runs/${l.run_id}`} className="mt-1 inline-block text-xs text-brand-700 underline">{ago(l.at)} · voir le détail</Link></>}
        {!!s.coverage[t.id]?.length && <p className="mt-1 text-xs text-amber-700">Profil incomplet : {s.coverage[t.id].join(", ")}</p>}
      </div>;
    })}</div>
    <Card title="Exécutions" padded={false} className="mt-4">
      {!s.runs?.length ? <p className="px-5 py-8 text-center text-sm text-zinc-500">Aucune exécution pour l'instant.</p> :
        <ul className="divide-y divide-zinc-100">{s.runs.map((r) => (
          <li key={r.id}><Link to={`/app/logic/runs/${r.id}`} className="flex flex-wrap items-center gap-3 px-5 py-3 text-sm hover:bg-zinc-50">
            <ResultBadge status={r.status} /><span className="font-medium">{TRIGGER_SHORT[r.trigger]}</span>{r.label && <span className="text-zinc-500">{r.label}</span>}
            <span className="text-zinc-500">{r.counts.passed} réussi(s) · {r.counts.failed} échoué(s){r.counts.error ? ` · ${r.counts.error} erreur(s)` : ""}{r.counts.skipped ? ` · ${r.counts.skipped} non joué(s)` : ""}</span>
            <span className="ml-auto text-zinc-500">{dateTime(r.created)}</span></Link></li>))}</ul>}
    </Card>
  </>;
}

function Launch({ s, tests, canEdit, onDone }: { s: Suite; tests: TestMeta[]; canEdit: boolean; onDone: (id: number) => void }) {
  const [chosen, setChosen] = useState<TestId[]>(s.tests);
  const [label, setLabel] = useState("");
  const [confirm, setConfirm] = useState(false);
  const writes = tests.filter((t) => t.kind === "write" && chosen.includes(t.id) && planFor(t, s).mode === "complet");
  const run = useMutation({ mutationFn: () => scoped<{ id: number }>(`/api/logic/suites/${s.id}/run`, "POST", { tests: chosen, label, confirm: true }),
    onSuccess: (r) => { setConfirm(false); onDone(r.id); } });
  return <Card title="Lancer maintenant">
    <ul className="space-y-2">{tests.map((t) => { const p = planFor(t, s); return (
      <li key={t.id}><label className="flex items-start gap-3 text-sm">
        <input type="checkbox" className="mt-1" checked={chosen.includes(t.id)} disabled={!canEdit}
          onChange={(e) => setChosen(e.target.checked ? [...chosen, t.id] : chosen.filter((x) => x !== t.id))} />
        <span><span className="font-medium">{t.label}</span> <span className="text-zinc-500">· {p.mode}{p.why ? ` (${p.why})` : ""}</span>
          <span className="block text-xs text-zinc-500">{t.goal}</span></span></label></li>); })}</ul>
    <div className="mt-4 flex flex-wrap items-end gap-3">
      <div className="min-w-64 flex-1"><Field label="Libellé (facultatif)"><Input value={label} placeholder="Avant la mise en ligne du nouveau panier" onChange={(e) => setLabel(e.target.value)} /></Field></div>
      {canEdit && <Button disabled={!chosen.length} loading={run.isPending} onClick={() => writes.length ? setConfirm(true) : run.mutate()}><Play className="size-4" />Lancer {chosen.length} test(s)</Button>}
    </div>
    {!canEdit && <p className="mt-3 text-sm text-zinc-500">Seuls les administrateurs de ton entreprise lancent les tests.</p>}
    <div className="mt-3"><ErrorBox error={run.error} /></div>
    <Modal open={confirm} title="Lancer des tests qui écrivent sur la pré-production ?" onClose={() => setConfirm(false)}>
      <p className="text-sm text-zinc-600">{writes.map((t) => t.label).join(", ")} vont créer des commandes de test, modifier le stock du produit de test{writes.some((t) => t.id === "outage") ? " et couper le prestataire de paiement le temps du test" : ""} sur <strong>{s.base_url}</strong>.</p>
      <p className="mt-2 text-sm text-zinc-600">Accord donné par {s.consent?.signer_name} le {dateTime(s.consent?.created)}.</p>
      <ErrorBox error={run.error} />
      <div className="mt-5 flex justify-end gap-2"><Button variant="secondary" onClick={() => setConfirm(false)}>Annuler</Button>
        <Button loading={run.isPending} onClick={() => run.mutate()}>Confirmer et lancer</Button></div>
    </Modal>
  </Card>;
}

function PlanningTab({ s, canEdit, set }: { s: Suite; canEdit: boolean; set: (s: Suite) => void }) {
  const [p, setP] = useState(s.planning);
  const [peak, setPeak] = useState({ at: "", label: "" });
  const [token, setToken] = useState<string | null>(null);
  const save = useMutation({ mutationFn: () => scoped<Suite>(`/api/logic/suites/${s.id}/planning`, "PUT", p), onSuccess: set });
  const ci = useMutation({ mutationFn: () => scoped<{ token: string }>(`/api/logic/suites/${s.id}/ci-token`, "POST"), onSuccess: (r) => setToken(r.token) });
  const hook = `${window.location.origin}/api/logic/hooks/release`;
  const curl = `curl -fsS -X POST ${hook} \\\n  -H "Authorization: Bearer ${token ?? "$LOGIC_TOKEN"}" \\\n  -H "Content-Type: application/json" \\\n  -d '{"version": "'"$GIT_TAG"'"}'`;
  return <div className="grid gap-4 lg:grid-cols-2">
    <Card title="Planification">
      <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
        <Field label="En continu" hint="Autorisation, isolation et transitions, en lecture seule, avec les comptes de test : possible sur la production.">
          <Select disabled={!canEdit} value={p.continuous_minutes} onChange={(e) => setP({ ...p, continuous_minutes: Number(e.target.value) })}>
            <option value={0}>Désactivé</option><option value={15}>Toutes les 15 min</option><option value={30}>Toutes les 30 min</option><option value={60}>Toutes les heures</option></Select></Field>
        <div className="grid grid-cols-3 items-end gap-3">
          <label className="flex items-center gap-2 pb-2 text-sm"><input type="checkbox" disabled={!canEdit} checked={p.weekly_active} onChange={(e) => setP({ ...p, weekly_active: e.target.checked })} />Chaque semaine</label>
          <Field label="Jour"><Select disabled={!canEdit || !p.weekly_active} value={p.weekly_day} onChange={(e) => setP({ ...p, weekly_day: Number(e.target.value) })}>{WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</Select></Field>
          <Field label="Heure (Maroc)"><Select disabled={!canEdit || !p.weekly_active} value={p.weekly_hour} onChange={(e) => setP({ ...p, weekly_hour: Number(e.target.value) })}>{Array.from({ length: 24 }, (_, h) => <option key={h} value={h}>{String(h).padStart(2, "0")}:00</option>)}</Select></Field>
        </div>
        <div>
          <div className="mb-1 text-sm font-medium text-zinc-700">Avant les pics de trafic</div>
          <ul className="mb-2 space-y-1 text-sm">{p.peaks.map((x, i) => <li key={i} className="flex items-center gap-2">
            <span>{x.label || "Pic"} · {dateTime(x.at)}</span>{x.done && <span className="text-xs text-zinc-500">(joué)</span>}
            {canEdit && <button type="button" aria-label="Retirer" onClick={() => setP({ ...p, peaks: p.peaks.filter((_, j) => j !== i) })}><X className="size-4 text-zinc-400" /></button>}</li>)}</ul>
          {canEdit && <div className="flex flex-wrap items-end gap-2">
            <Input type="datetime-local" value={peak.at} onChange={(e) => setPeak({ ...peak, at: e.target.value })} aria-label="Date du pic" />
            <Input placeholder="Black Friday, Ramadan..." value={peak.label} onChange={(e) => setPeak({ ...peak, label: e.target.value })} aria-label="Nom du pic" />
            <Button type="button" size="sm" variant="secondary" disabled={!peak.at} onClick={() => { setP({ ...p, peaks: [...p.peaks, { at: new Date(peak.at).getTime() / 1000, label: peak.label }] }); setPeak({ at: "", label: "" }); }}><Plus className="size-4" />Ajouter</Button></div>}
          <div className="mt-2 w-48"><Field label="Heures avant le pic"><Input type="number" min={1} max={168} disabled={!canEdit} value={p.peak_hours_before} onChange={(e) => setP({ ...p, peak_hours_before: Number(e.target.value) })} /></Field></div>
        </div>
        <p className="text-xs text-zinc-500">Les planifications (hebdo, pics, continu) ne jouent jamais les tests qui écrivent : concurrence, idempotence, panne et intégrité se lancent à la demande ou à une release.</p>
        <ErrorBox error={save.error} />
        {canEdit && <Button type="submit" loading={save.isPending}><Save className="size-4" />Enregistrer</Button>}
        {save.isSuccess && <span className="ml-3 text-sm text-[#006c10]">Enregistré.</span>}
      </form>
    </Card>
    <Card title="À chaque release (CI / webhook)">
      <p className="text-sm text-zinc-600">Ta CI appelle cette adresse après chaque déploiement sur la pré-production : la suite se lance, avec les tests qui écrivent si ton accord est valide.</p>
      {canEdit && <Button className="mt-3" variant="secondary" loading={ci.isPending} onClick={() => ci.mutate()}><KeyRound className="size-4" />{s.planning.ci_token ? "Remplacer le jeton" : "Créer un jeton"}</Button>}
      {token && <p className="mt-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900 ring-1 ring-amber-200">Copie ce jeton maintenant, il ne sera plus affiché : <code className="break-all font-mono">{token}</code></p>}
      <pre className="mt-3 overflow-x-auto rounded-lg bg-zinc-950 p-3 text-xs text-zinc-200">{curl}</pre>
      <Button size="sm" variant="ghost" onClick={() => navigator.clipboard.writeText(curl)}><Copy className="size-4" />Copier</Button>
    </Card>
  </div>;
}

function Agreements({ s, set, isClientAdmin, consentText, days }: { s: Suite; set: (s: Suite) => void; isClientAdmin: boolean; consentText: string; days: number }) {
  const [signer, setSigner] = useState("");
  const [accept, setAccept] = useState(false);
  const now = Math.floor(Date.now() / 1000);
  const [lc, setLc] = useState({ signer_name: "", accept: false, max_vus: 50, max_duration_min: 10, window_start: "", window_end: "" });
  const give = useMutation({ mutationFn: (body: object) => scoped<Suite>(`/api/logic/suites/${s.id}/consents`, "POST", body), onSuccess: (x) => { set(x); setAccept(false); } });
  const revoke = useMutation({ mutationFn: (id: number) => scoped<Suite>(`/api/logic/suites/${s.id}/consents/${id}`, "DELETE"), onSuccess: set });
  const ts = (v: string) => v ? new Date(v).getTime() / 1000 : now;
  return <div className="grid gap-4 lg:grid-cols-2">
    <Card title="Accord pour les tests sur staging">
      {s.environment !== "staging" ? <p className="text-sm text-zinc-600">Cette suite vise la production : seuls les tests en lecture y sont joués, aucun accord n'est nécessaire.</p> : <>
        {s.consent ? <div className="rounded-lg bg-green-50 px-3 py-2 text-sm text-green-900 ring-1 ring-green-200">
          Accord valide, donné par <strong>{s.consent.signer_name}</strong> le {dateTime(s.consent.created)}, jusqu'au {dateTime(s.consent.expires)}.
          <Button size="sm" variant="ghost" className="ml-2" loading={revoke.isPending} onClick={() => revoke.mutate(s.consent!.id)}>Révoquer</Button></div>
          : <p className="text-sm text-amber-800">Pas d'accord valide : concurrence, idempotence, panne et intégrité ne seront pas joués.</p>}
        <blockquote className="mt-4 border-l-2 border-zinc-300 pl-3 text-sm text-zinc-600">{consentText.replace("{url}", s.base_url)}</blockquote>
        {isClientAdmin ? <form className="mt-4 space-y-3" onSubmit={(e) => { e.preventDefault(); give.mutate({ kind: "staging", signer_name: signer, accept }); }}>
          <Field label="Nom et fonction du signataire"><Input required minLength={3} value={signer} placeholder="Amina Alami, directrice e-commerce" onChange={(e) => setSigner(e.target.value)} /></Field>
          <label className="flex items-start gap-2 text-sm"><input type="checkbox" className="mt-1" checked={accept} onChange={(e) => setAccept(e.target.checked)} />J'ai lu ce texte et je donne mon accord, valable {days} jours.</label>
          <ErrorBox error={give.error} />
          <Button type="submit" disabled={!accept} loading={give.isPending}><FileSignature className="size-4" />Signer l'accord</Button>
        </form> : <p className="mt-4 text-sm text-zinc-500">L'accord est donné par un administrateur du client, depuis son propre compte.</p>}
      </>}
    </Card>
    <Card title="Accord pour un test de charge">
      {s.load_consent ? <div className="rounded-lg bg-green-50 px-3 py-2 text-sm text-green-900 ring-1 ring-green-200">
        Jusqu'à {s.load_consent.details.max_vus} utilisateurs pendant {s.load_consent.details.max_duration_min} min, du {dateTime(s.load_consent.details.window_start)} au {dateTime(s.load_consent.details.window_end)}, signé par {s.load_consent.signer_name}.
        <Button size="sm" variant="ghost" className="ml-2" onClick={() => revoke.mutate(s.load_consent!.id)}>Révoquer</Button></div>
        : <p className="text-sm text-zinc-600">Aucun test de charge sans accord écrit : il fixe l'adresse, le nombre d'utilisateurs, la durée et la période.</p>}
      {isClientAdmin && <form className="mt-4 grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); give.mutate({ ...lc, kind: "load", window_start: ts(lc.window_start), window_end: ts(lc.window_end) }); }}>
        <Field label="Utilisateurs virtuels au plus"><Input type="number" min={1} max={500} value={lc.max_vus} onChange={(e) => setLc({ ...lc, max_vus: Number(e.target.value) })} /></Field>
        <Field label="Durée max. par test (min)"><Input type="number" min={1} max={30} value={lc.max_duration_min} onChange={(e) => setLc({ ...lc, max_duration_min: Number(e.target.value) })} /></Field>
        <Field label="À partir du"><Input type="datetime-local" required value={lc.window_start} onChange={(e) => setLc({ ...lc, window_start: e.target.value })} /></Field>
        <Field label="Jusqu'au"><Input type="datetime-local" required value={lc.window_end} onChange={(e) => setLc({ ...lc, window_end: e.target.value })} /></Field>
        <div className="sm:col-span-2"><Field label="Nom et fonction du signataire"><Input required minLength={3} value={lc.signer_name} onChange={(e) => setLc({ ...lc, signer_name: e.target.value })} /></Field></div>
        <label className="flex items-start gap-2 text-sm sm:col-span-2"><input type="checkbox" className="mt-1" checked={lc.accept} onChange={(e) => setLc({ ...lc, accept: e.target.checked })} />J'autorise ce test de charge sur {s.base_url}, je suis habilité à le faire et j'ai prévenu mon hébergeur si son contrat l'exige.</label>
        <div className="sm:col-span-2"><Button type="submit" disabled={!lc.accept} loading={give.isPending}><FileSignature className="size-4" />Signer l'accord de charge</Button></div>
      </form>}
    </Card>
    {!!s.consents?.length && <Card title="Historique des accords" padded={false} className="lg:col-span-2"><ul className="divide-y divide-zinc-100 text-sm">{s.consents.map((c) => (
      <li key={c.id} className="px-5 py-3"><span className="font-medium">{c.kind === "load" ? "Charge" : "Staging"}</span> · {c.signer_name} · {dateTime(c.created)}
        {c.revoked ? <span className="text-zinc-500"> · révoqué le {dateTime(c.revoked)}</span> : c.expires < now ? <span className="text-zinc-500"> · expiré</span> : <span className="text-[#006c10]"> · valide</span>}
        <p className="mt-1 text-xs text-zinc-500">{c.text}</p></li>))}</ul></Card>}
  </div>;
}

function ProfileTab({ s, tests, canEdit, set }: { s: Suite; tests: TestMeta[]; canEdit: boolean; set: (s: Suite) => void }) {
  const [json, setJson] = useState(JSON.stringify(s.profile, null, 2));
  const [name, setName] = useState(s.name);
  const [chosen, setChosen] = useState<TestId[]>(s.tests);
  const [secrets, setSecrets] = useState<Record<string, string>>({});
  const navigate = useNavigate();
  useEffect(() => setJson(JSON.stringify(s.profile, null, 2)), [s.profile]);
  const save = useMutation({ mutationFn: () => scoped<Suite>(`/api/logic/suites/${s.id}`, "PUT", { name, profile: json, tests: chosen, secrets }),
    onSuccess: (x) => { set(x); setSecrets({}); } });
  const del = useMutation({ mutationFn: () => scoped(`/api/logic/suites/${s.id}`, "DELETE"), onSuccess: () => navigate("/app/logic") });
  return <form className="grid gap-4 lg:grid-cols-3" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
    <Card title="Profil de la boutique" className="lg:col-span-2">
      <p className="mb-3 text-sm text-zinc-600">{s.profile?.notes} Placeholders : <code>{"{account.email}"}</code>, <code>{"{product.id}"}</code>, <code>{"{order_id}"}</code> ; secrets : <code>{"${NOM}"}</code>, jamais en clair. Pour la panne, ajoute <code>fault_on</code>/<code>fault_off</code> ou un parcours <code>checkout_journey</code> avec <code>fault.block</code>.</p>
      <TextArea rows={28} value={json} disabled={!canEdit} spellCheck={false} onChange={(e) => setJson(e.target.value)} className="text-xs" aria-label="Profil JSON" />
    </Card>
    <div className="space-y-4">
      <Card title="Suite">
        <Field label="Nom"><Input value={name} disabled={!canEdit} onChange={(e) => setName(e.target.value)} /></Field>
        <div className="mt-3 space-y-1.5">{tests.map((t) => <label key={t.id} className="flex items-center gap-2 text-sm">
          <input type="checkbox" disabled={!canEdit} checked={chosen.includes(t.id)} onChange={(e) => setChosen(e.target.checked ? [...chosen, t.id] : chosen.filter((x) => x !== t.id))} />
          {t.label}{s.coverage[t.id]?.length ? <span className="text-xs text-amber-700">· manque {s.coverage[t.id].join(", ")}</span> : <span className="text-xs text-[#006c10]">· prêt</span>}</label>)}</div>
      </Card>
      <Card title="Secrets">
        {!Object.keys(s.secrets ?? {}).length ? <p className="text-sm text-zinc-500">Aucun secret dans ce profil.</p> :
          <div className="space-y-3">{Object.entries(s.secrets ?? {}).map(([k, set_]) => (
            <Field key={k} label={k} hint={set_ ? "Défini. Laisse vide pour le garder." : "À définir"}>
              <Input type="password" autoComplete="new-password" disabled={!canEdit} value={secrets[k] ?? ""} placeholder={set_ ? "••••••••" : ""} onChange={(e) => setSecrets({ ...secrets, [k]: e.target.value })} /></Field>))}</div>}
        <p className="mt-3 text-xs text-zinc-500">Utilise des comptes et des clés réservés aux tests, jamais ceux de vrais clients.</p>
      </Card>
      <ErrorBox error={save.error || del.error} />
      {canEdit && <div className="flex gap-2"><Button type="submit" loading={save.isPending}><Save className="size-4" />Enregistrer</Button>
        <Button type="button" variant="danger" loading={del.isPending} onClick={() => del.mutate()} aria-label="Supprimer la suite"><Trash2 className="size-4" /></Button></div>}
      {save.isSuccess && <p className="text-sm text-[#006c10]">Profil enregistré.</p>}
    </div>
  </form>;
}

function LoadTab({ s, staff, limits }: { s: Suite; staff: boolean; limits?: { max_vus: number; max_duration_min: number } }) {
  const qc = useQueryClient();
  const [p, setP] = useState({ vus: 20, duration_s: 300, p95_ms: 2000, paths: "/" });
  const body = { ...p, paths: p.paths.split(/[\n,]/).map((x) => x.trim()).filter(Boolean) };
  const go = useMutation({ mutationFn: () => scoped(`/api/logic/suites/${s.id}/load`, "POST", body), onSuccess: () => qc.invalidateQueries({ queryKey: ["logic-suite", String(s.id)] }) });
  const org = currentOrg();
  const script = `/api/logic/suites/${s.id}/load-script?org=${org}&vus=${p.vus}&duration_s=${p.duration_s}&p95_ms=${p.p95_ms}&paths=${encodeURIComponent(body.paths.join(","))}`;
  const last = s.loads?.[0]?.result;
  return <div className="grid gap-4 lg:grid-cols-3">
    <Card title="Test de charge (k6)" className="lg:col-span-1">
      {!s.load_consent && <p className="mb-3 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-900 ring-1 ring-amber-200">Aucun accord écrit valide : le test sera refusé. L'accord se signe dans l'onglet « Accords ».</p>}
      {staff ? <form className="space-y-3" onSubmit={(e) => { e.preventDefault(); go.mutate(); }}>
        <Field label={`Utilisateurs virtuels (max. ${s.load_consent?.details.max_vus ?? limits?.max_vus})`}><Input type="number" min={1} max={500} value={p.vus} onChange={(e) => setP({ ...p, vus: Number(e.target.value) })} /></Field>
        <Field label="Durée (s)"><Input type="number" min={30} max={1800} value={p.duration_s} onChange={(e) => setP({ ...p, duration_s: Number(e.target.value) })} /></Field>
        <Field label="Seuil p95 (ms)"><Input type="number" min={100} value={p.p95_ms} onChange={(e) => setP({ ...p, p95_ms: Number(e.target.value) })} /></Field>
        <Field label="Pages visitées" hint="Une par ligne, depuis l'adresse de la suite"><TextArea rows={3} value={p.paths} onChange={(e) => setP({ ...p, paths: e.target.value })} /></Field>
        <ErrorBox error={go.error} />
        <div className="flex flex-wrap gap-2"><Button type="submit" loading={go.isPending}><Gauge className="size-4" />Lancer</Button>
          <a href={script}><Button type="button" variant="secondary"><Download className="size-4" />Script k6</Button></a></div>
      </form> : <p className="text-sm text-zinc-600">Les tests de charge sont pilotés par l'équipe de la plateforme, dans les limites de ton accord écrit. Les résultats s'affichent ici.</p>}
    </Card>
    <div className="space-y-4 lg:col-span-2">
      {last && !last.error && <div className="grid grid-cols-2 gap-4 sm:grid-cols-4">
        <Kpi label="Requêtes" value={last.requests ?? "–"} hint={`${last.rps ?? 0} / s`} />
        <Kpi label="p95" value={`${last.p95_ms ?? "–"} ms`} tone={last.ok ? "good" : "critical"} />
        <Kpi label="Moyenne" value={`${last.avg_ms ?? "–"} ms`} />
        <Kpi label="Erreurs" value={`${last.error_rate ?? 0} %`} tone={(last.error_rate ?? 0) < 1 ? "good" : "critical"} /></div>}
      <Card title="Historique" padded={false}>{!s.loads?.length ? <p className="px-5 py-8 text-center text-sm text-zinc-500">Aucun test de charge.</p> :
        <ul className="divide-y divide-zinc-100 text-sm">{s.loads.map((l) => <li key={l.id} className="flex flex-wrap items-center gap-3 px-5 py-3">
          <ResultBadge status={l.status} /><span>{l.params.vus} utilisateurs · {Math.round(l.params.duration_s / 60)} min</span>
          <span className="text-zinc-500">{l.result.error ?? (l.result.p95_ms != null ? `p95 ${l.result.p95_ms} ms · ${l.result.error_rate} % d'erreurs` : "")}</span>
          <span className="ml-auto text-zinc-500">{dateTime(l.created)}</span></li>)}</ul>}</Card>
    </div>
  </div>;
}

export default function SuitePage() {
  const { id = "" } = useParams();
  const { me } = useSession();
  const [params, setParams] = useSearchParams();
  const tab = (params.get("tab") as Tab) || "rapport";
  const catalog = useCatalog();
  const { q, set } = useSuite(id);
  const navigate = useNavigate();
  if (q.isLoading || catalog.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const s = q.data!;
  const tests = catalog.data?.tests ?? [];
  const canEdit = me?.role !== "member";
  const busy = s.runs?.find((r) => r.status === "queued" || r.status === "running");
  return <>
    <Link to="/app/logic" className="mb-4 inline-flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-800"><ArrowLeft className="size-4" />Tests de logique métier</Link>
    <PageHeader title={<span className="flex flex-wrap items-center gap-3">{s.name}<EnvBadge env={s.environment} /></span>}
      subtitle={<>{PLATFORM_LABEL[s.platform] ?? s.platform} · {s.base_url}{s.consent ? ` · accord valide jusqu'au ${dateTime(s.consent.expires)}` : s.environment === "staging" ? " · sans accord : tests en lecture seulement" : ""}</>} />
    {busy && <div role="status" className="mb-4 rounded-lg bg-brand-50 px-3 py-2 text-sm text-brand-900 ring-1 ring-brand-100">Exécution en cours… <Link className="font-medium underline" to={`/app/logic/runs/${busy.id}`}>suivre</Link></div>}
    <div className="mb-4 overflow-x-auto"><Segmented value={tab} onChange={(t) => setParams({ tab: t })} options={TABS} /></div>
    {tab === "rapport" && <Report s={s} tests={tests} />}
    {tab === "lancer" && <Launch s={s} tests={tests} canEdit={canEdit} onDone={(rid) => navigate(`/app/logic/runs/${rid}`)} />}
    {tab === "planning" && <PlanningTab s={s} canEdit={canEdit} set={set} />}
    {tab === "accords" && <Agreements s={s} set={set} isClientAdmin={me?.role === "admin"} consentText={catalog.data?.consent_text ?? ""} days={catalog.data?.consent_days ?? 90} />}
    {tab === "profil" && <ProfileTab s={s} tests={tests} canEdit={canEdit} set={set} />}
    {tab === "charge" && <LoadTab s={s} staff={isStaff(me?.role)} limits={catalog.data?.load_limits} />}
  </>;
}
