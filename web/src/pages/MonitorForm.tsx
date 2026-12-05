import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowDown, ArrowLeft, ArrowUp, Braces, Globe, ListChecks, Plus, Route, Trash2 } from "lucide-react";
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import { Button, Card, ErrorBox, Field, Input, PageHeader, Segmented, Select, Spinner, TextArea } from "../components/ui";
import { api, scoped, type Journey, type JourneyStep, type Monitor, type Plan } from "../lib/api";

const ACTIONS: { value: string; label: string; fields: (keyof JourneyStep)[] }[] = [
  { value: "click", label: "Appuyer sur", fields: ["text", "role", "label", "selector"] },
  { value: "fill", label: "Remplir", fields: ["label", "placeholder", "selector", "value"] },
  { value: "expect", label: "Vérifier le texte", fields: ["text", "selector", "absent"] },
  { value: "select", label: "Choisir dans une liste", fields: ["label", "selector", "value"] },
  { value: "press", label: "Touche", fields: ["key"] },
  { value: "goto", label: "Ouvrir l'adresse", fields: ["url"] },
  { value: "wait", label: "Attendre (ms)", fields: ["ms"] },
];
const FIELD_LABEL: Partial<Record<keyof JourneyStep, string>> = {
  text: "Texte visible", role: "Rôle (button, link...)", label: "Libellé du champ", placeholder: "Texte indicatif",
  selector: "Sélecteur CSS", value: "Valeur (${VARIABLE} pour un secret)", key: "Touche (Enter...)", url: "Adresse", ms: "Millisecondes", absent: "Doit avoir disparu",
};
const BLANK: Journey = { url: "https://", device: "Pixel 7", locale: "fr-MA", steps: [{ name: "", action: "expect", text: "" }] };

function StepRow({ step, index, count, onChange, onMove, onRemove }: { step: JourneyStep; index: number; count: number;
  onChange: (s: JourneyStep) => void; onMove: (d: -1 | 1) => void; onRemove: () => void }) {
  const def = ACTIONS.find((a) => a.value === step.action) ?? ACTIONS[0];
  return (
    <li className="rounded-lg bg-zinc-50 p-3 ring-1 ring-zinc-200">
      <div className="flex flex-wrap items-center gap-2">
        <span className="flex size-6 items-center justify-center rounded-full bg-brand-900 text-xs font-semibold text-white">{index + 1}</span>
        <Select value={step.action} onChange={(e) => onChange({ name: step.name, action: e.target.value })} className="w-auto" aria-label="Action">
          {ACTIONS.map((a) => <option key={a.value} value={a.value}>{a.label}</option>)}
        </Select>
        <Input value={step.name ?? ""} placeholder="Nom de l'étape (affiché dans les alertes)" onChange={(e) => onChange({ ...step, name: e.target.value })} className="min-w-48 flex-1" aria-label="Nom de l'étape" />
        <div className="flex gap-1">
          <Button type="button" size="sm" variant="ghost" disabled={index === 0} onClick={() => onMove(-1)} aria-label="Monter"><ArrowUp className="size-4" /></Button>
          <Button type="button" size="sm" variant="ghost" disabled={index === count - 1} onClick={() => onMove(1)} aria-label="Descendre"><ArrowDown className="size-4" /></Button>
          <Button type="button" size="sm" variant="ghost" onClick={onRemove} aria-label="Supprimer l'étape"><Trash2 className="size-4" /></Button>
        </div>
      </div>
      <div className="mt-2 grid gap-2 sm:grid-cols-2">
        {def.fields.map((f) => f === "absent" ? (
          <label key={f} className="flex items-center gap-2 text-sm"><input type="checkbox" checked={!!step.absent} onChange={(e) => onChange({ ...step, absent: e.target.checked || undefined })} />{FIELD_LABEL[f]}</label>
        ) : (
          <Input key={f} placeholder={FIELD_LABEL[f]} aria-label={FIELD_LABEL[f]} value={String(step[f] ?? "")}
            onChange={(e) => onChange({ ...step, [f]: f === "ms" ? Number(e.target.value) || undefined : e.target.value || undefined })} />
        ))}
      </div>
    </li>
  );
}

export default function MonitorForm() {
  const { id } = useParams();
  const navigate = useNavigate();
  const qc = useQueryClient();
  const existing = useQuery({ queryKey: ["monitor", id], enabled: !!id, queryFn: () => scoped<Monitor>(`/api/monitors/${id}`) });
  const plans = useQuery({ queryKey: ["plans"], queryFn: () => api<Record<string, Plan>>("/api/plans") });
  const list = useQuery({ queryKey: ["monitors"], queryFn: () => scoped<{ org: { plan: string } }>("/api/monitors") });
  const [type, setType] = useState<"http" | "journey">("http");
  const [form, setForm] = useState({ name: "", url: "https://", interval_minutes: 5, timeout_seconds: 15, keyword: "", expect_low: 200, expect_high: 399, ssl_warn_days: 14 });
  const [journey, setJourney] = useState<Journey>(BLANK);
  const [raw, setRaw] = useState<string | null>(null);

  useEffect(() => {
    const m = existing.data;
    if (!m) return;
    setType(m.type);
    setForm({ name: m.name, url: m.url, interval_minutes: m.interval_minutes, timeout_seconds: m.timeout_seconds, keyword: m.keyword,
      expect_low: m.expect_low, expect_high: m.expect_high, ssl_warn_days: m.ssl_warn_days });
    if (m.journey) setJourney(m.journey);
  }, [existing.data]);

  const plan = plans.data && list.data ? plans.data[list.data.org.plan] : undefined;
  const save = useMutation({
    mutationFn: () => {
      let j: Journey | undefined;
      if (type === "journey") {
        try { j = raw !== null ? JSON.parse(raw) : journey; } catch { throw new Error("Le JSON du parcours est invalide."); }
      }
      const body = { ...form, type, journey: j, paused: existing.data?.paused };
      return id ? scoped<Monitor>(`/api/monitors/${id}`, "PUT", body) : scoped<Monitor>("/api/monitors", "POST", body);
    },
    onSuccess: (m) => { qc.invalidateQueries(); navigate(`/app/monitors/${m.id}`); },
  });
  if (id && existing.isLoading) return <Spinner />;
  const set = (k: keyof typeof form) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [k]: e.target.type === "number" ? Number(e.target.value) : e.target.value });
  const steps = journey.steps;
  const setSteps = (s: JourneyStep[]) => setJourney({ ...journey, steps: s });
  return (
    <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }} className="mx-auto max-w-3xl">
      <Link to={id ? `/app/monitors/${id}` : "/app"} className="mb-4 inline-flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-800"><ArrowLeft className="size-4" />Retour</Link>
      <PageHeader title={id ? "Modifier le service" : "Ajouter un service"} subtitle={plan && `Plan ${plan.label} : jusqu'à ${plan.monitors} services dont ${plan.journeys} parcours, vérification toutes les ${plan.min_interval} min au plus vite.`} />
      <Card>
        <div className="space-y-5">
          {!id && <Segmented value={type} onChange={(v) => { setType(v); setForm({ ...form, interval_minutes: v === "http" ? 5 : 15 }); }}
            options={[{ value: "http", label: "Site web (disponibilité)" }, { value: "journey", label: "Parcours (connexion, paiement...)" }]} />}
          <Field label="Nom"><Input required value={form.name} onChange={set("name")} placeholder={type === "http" ? "Site vitrine" : "Connexion et solde"} /></Field>
          {type === "http" && <>
            <Field label="Adresse" hint="La page est appelée comme par un navigateur ; les redirections sont suivies."><Input required type="url" value={form.url} onChange={set("url")} /></Field>
            <Field label="Texte attendu dans la page" hint="Optionnel. Détecte une page blanche ou une page d'erreur qui répond quand même."><Input value={form.keyword} onChange={set("keyword")} placeholder="Bienvenue" /></Field>
          </>}
          <div className="grid gap-4 sm:grid-cols-3">
            <Field label="Intervalle (minutes)"><Input type="number" min={plan?.min_interval ?? 1} max={1440} value={form.interval_minutes} onChange={set("interval_minutes")} /></Field>
            <Field label="Délai maximal (s)"><Input type="number" min={1} max={60} value={form.timeout_seconds} onChange={set("timeout_seconds")} /></Field>
            {type === "http" && <Field label="Alerte SSL (jours avant)"><Input type="number" min={0} max={90} value={form.ssl_warn_days} onChange={set("ssl_warn_days")} /></Field>}
          </div>
          {type === "http" && <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Code HTTP minimal accepté"><Input type="number" min={100} max={599} value={form.expect_low} onChange={set("expect_low")} /></Field>
            <Field label="Code HTTP maximal accepté"><Input type="number" min={100} max={599} value={form.expect_high} onChange={set("expect_high")} /></Field>
          </div>}
        </div>
      </Card>
      {type === "journey" && (
        <Card className="mt-4" title={<span className="flex items-center gap-2"><Route className="size-4" />Parcours</span>}
          action={<Button type="button" size="sm" variant="ghost" onClick={() => setRaw(raw === null ? JSON.stringify(journey, null, 2) : null)}>
            {raw === null ? <><Braces className="size-4" />JSON</> : <><ListChecks className="size-4" />Éditeur</>}</Button>}>
          {raw !== null ? <TextArea rows={18} value={raw} onChange={(e) => setRaw(e.target.value)} aria-label="Parcours en JSON" /> : (
            <div className="space-y-4">
              <div className="grid gap-4 sm:grid-cols-3">
                <div className="sm:col-span-2"><Field label="Page de départ"><Input required type="url" value={journey.url} onChange={(e) => setJourney({ ...journey, url: e.target.value })} /></Field></div>
                <Field label="Appareil"><Select value={journey.device ?? ""} onChange={(e) => setJourney({ ...journey, device: e.target.value || undefined })}>
                  <option value="">Ordinateur</option><option>Pixel 7</option><option>Galaxy S24</option><option>iPhone SE</option><option>iPhone 15 Pro Max</option></Select></Field>
              </div>
              <ol className="space-y-2">{steps.map((s, i) => (
                <StepRow key={i} step={s} index={i} count={steps.length}
                  onChange={(n) => setSteps(steps.map((x, j) => j === i ? n : x))}
                  onRemove={() => setSteps(steps.filter((_, j) => j !== i))}
                  onMove={(d) => { const c = [...steps]; [c[i], c[i + d]] = [c[i + d], c[i]]; setSteps(c); }} />))}</ol>
              <Button type="button" variant="secondary" size="sm" onClick={() => setSteps([...steps, { action: "click", text: "" }])}><Plus className="size-4" />Ajouter une étape</Button>
              <p className="text-xs text-zinc-500">Les mots de passe ne s'écrivent jamais ici : mets <code>{"${JOURNEY_PASSWORD}"}</code> et définis la variable sur le serveur. Utilise un compte de test.</p>
            </div>
          )}
        </Card>
      )}
      <div className="mt-4 space-y-3"><ErrorBox error={save.error} />
        <div className="flex justify-end gap-2"><Link to={id ? `/app/monitors/${id}` : "/app"}><Button type="button" variant="secondary">Annuler</Button></Link>
          <Button type="submit" loading={save.isPending}>{type === "http" ? <Globe className="size-4" /> : <Route className="size-4" />}{id ? "Enregistrer" : "Commencer la surveillance"}</Button></div></div>
    </form>
  );
}
