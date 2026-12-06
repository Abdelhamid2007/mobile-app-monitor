import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { clsx } from "clsx";
import { Lock, Plus, ShieldCheck, Workflow } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { ResultBadge } from "../../components/logic";
import { Button, Card, Empty, ErrorBox, Field, Input, Modal, PageHeader, Select, Spinner } from "../../components/ui";
import { scoped } from "../../lib/api";
import { ago } from "../../lib/format";
import { PLATFORM_LABEL, type Catalog, type Suite, type TestId } from "../../lib/logic";
import { useSession } from "../../lib/session";

export const useCatalog = () => useQuery({ queryKey: ["logic-catalog"], staleTime: 3600_000, queryFn: () => scoped<Catalog>("/api/logic/catalog") });

export function EnvBadge({ env }: { env: string }) {
  return <span className={clsx("inline-flex items-center gap-1 rounded px-1.5 py-0.5 text-xs font-medium ring-1",
    env === "production" ? "bg-sky-50 text-sky-800 ring-sky-200" : "bg-violet-50 text-violet-800 ring-violet-200")}>
    {env === "production" ? "Production · lecture seule" : "Staging"}</span>;
}

export default function Suites() {
  const { me } = useSession();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const catalog = useCatalog();
  const q = useQuery({ queryKey: ["logic-suites"], queryFn: () => scoped<{ suites: Suite[] }>("/api/logic/suites"), refetchInterval: 15_000 });
  const [form, setForm] = useState<{ name: string; template: string; base_url: string; environment: string } | null>(null);
  const create = useMutation({ mutationFn: () => scoped<Suite>("/api/logic/suites", "POST", form),
    onSuccess: (s) => { qc.invalidateQueries({ queryKey: ["logic-suites"] }); navigate(`/app/logic/${s.id}?tab=profil`); } });
  const canEdit = me?.role !== "member";
  const tests = catalog.data?.tests ?? [];
  return (
    <>
      <PageHeader title="Tests de logique métier"
        subtitle="Ce que les tests de disponibilité ne voient pas : survente, double paiement, commande d'un autre client visible, panne du paiement, totaux faux, sessions mélangées, états de commande incohérents."
        actions={canEdit && <Button onClick={() => setForm({ name: "", template: "woocommerce", base_url: "", environment: "staging" })}><Plus className="size-4" />Nouvelle suite</Button>} />
      <div className="mb-6 grid gap-3 sm:grid-cols-2 xl:grid-cols-4">{tests.map((t) => (
        <div key={t.id} className="rounded-xl bg-white p-4 text-sm ring-1 ring-zinc-200/80 shadow-sm">
          <div className="flex items-center gap-2 font-medium">{t.kind === "write" ? <Lock className="size-4 text-violet-700" /> : <ShieldCheck className="size-4 text-sky-700" />}{t.label}</div>
          <p className="mt-1 text-zinc-600">{t.goal}</p>
          <p className="mt-2 text-xs text-zinc-500">{t.kind === "write" ? "Staging, à la demande, avec ton accord écrit" : "Aussi en continu sur la production (comptes de test)"}</p>
        </div>))}</div>
      <ErrorBox error={q.error} />
      {q.isLoading ? <Spinner /> : !q.data?.suites.length ? (
        <Empty icon={<Workflow className="size-6" />} title="Aucune suite de tests">
          Une suite décrit ta boutique (adresse, produit de test, comptes A, B et C) et les tests à jouer. Pars d'un modèle WooCommerce, Shopify ou YouCan, ou décris ton app sur mesure.
        </Empty>
      ) : (
        <Card padded={false}><ul className="divide-y divide-zinc-100">{q.data.suites.map((s) => {
          const ready = s.tests.filter((t: TestId) => !s.coverage[t]?.length).length;
          return (
            <li key={s.id}><Link to={`/app/logic/${s.id}`} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-4 hover:bg-zinc-50">
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2"><span className="font-medium text-zinc-900">{s.name}</span><EnvBadge env={s.environment} />
                  <span className="text-xs text-zinc-500">{PLATFORM_LABEL[s.platform] ?? s.platform}</span></div>
                <div className="mt-0.5 truncate text-sm text-zinc-500">{s.base_url} · {ready}/{s.tests.length} test(s) prêts
                  {s.planning.continuous_minutes ? ` · en continu toutes les ${s.planning.continuous_minutes} min` : ""}{s.planning.weekly_active ? " · chaque semaine" : ""}</div>
              </div>
              <div className="text-right text-sm">
                {s.last_run ? <><ResultBadge status={s.last_run.status} /><div className="mt-1 text-xs text-zinc-500">{ago(s.last_run.created)}</div></>
                  : <span className="text-xs text-zinc-500">Jamais lancée</span>}
              </div>
            </Link></li>);
        })}</ul></Card>
      )}
      <Modal open={!!form} title="Nouvelle suite de tests" onClose={() => setForm(null)}>
        {form && <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
          <Field label="Nom"><Input required minLength={2} value={form.name} placeholder="Boutique, pré-production" onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
          <Field label="Modèle" hint={catalog.data?.templates.find((t) => t.id === form.template)?.notes}>
            <Select value={form.template} onChange={(e) => setForm({ ...form, template: e.target.value })}>
              {catalog.data?.templates.map((t) => <option key={t.id} value={t.id}>{t.label}</option>)}</Select></Field>
          <Field label="Adresse de la boutique"><Input type="url" required placeholder="https://staging.ma-boutique.ma" value={form.base_url} onChange={(e) => setForm({ ...form, base_url: e.target.value })} /></Field>
          <Field label="Environnement" hint="Sur la production, seuls les tests en lecture (autorisation, isolation, transitions) sont joués, avec les comptes de test.">
            <Select value={form.environment} onChange={(e) => setForm({ ...form, environment: e.target.value })}>
              <option value="staging">Staging (pré-production)</option><option value="production">Production</option></Select></Field>
          <ErrorBox error={create.error} />
          <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setForm(null)}>Annuler</Button>
            <Button type="submit" loading={create.isPending}>Créer et compléter le profil</Button></div>
        </form>}
      </Modal>
    </>
  );
}
