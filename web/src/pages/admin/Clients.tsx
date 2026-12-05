import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Building2, ExternalLink, KeyRound, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Button, Card, ErrorBox, Field, Input, Modal, PageHeader, Select, Spinner } from "../../components/ui";
import { SignInBadges } from "../../components/security";
import { api, setCurrentOrg, type Plan } from "../../lib/api";
import { ago, dateTime, mad } from "../../lib/format";
import type { Org } from "./types";

export default function AdminClients() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["admin-orgs"], queryFn: () => api<{ orgs: Org[] }>("/api/admin/orgs") });
  const plans = useQuery({ queryKey: ["plans"], queryFn: () => api<Record<string, Plan>>("/api/plans") });
  const [creating, setCreating] = useState(false);
  const [form, setForm] = useState({ name: "", plan: "starter", admin_email: "", admin_name: "", admin_password: "" });
  const [removing, setRemoving] = useState<Org | null>(null);
  const [confirm, setConfirm] = useState("");
  const [reset, setReset] = useState<{ id: number; email: string } | null>(null);
  const [password, setPassword] = useState("");
  const refresh = () => { qc.invalidateQueries({ queryKey: ["admin-orgs"] }); qc.invalidateQueries({ queryKey: ["admin-overview"] }); qc.invalidateQueries({ queryKey: ["admin-orgs-lite"] }); };
  const create = useMutation({ mutationFn: () => api("/api/admin/orgs", { method: "POST", body: form }),
    onSuccess: () => { setCreating(false); setForm({ name: "", plan: "starter", admin_email: "", admin_name: "", admin_password: "" }); refresh(); } });
  const update = useMutation({ mutationFn: (v: { id: number; plan?: string; active?: boolean }) => api(`/api/admin/orgs/${v.id}`, { method: "PUT", body: v }), onSuccess: refresh });
  const remove = useMutation({ mutationFn: (o: Org) => api(`/api/admin/orgs/${o.id}?confirm=${encodeURIComponent(confirm)}`, { method: "DELETE" }),
    onSuccess: () => { setRemoving(null); setConfirm(""); refresh(); } });
  const resetPw = useMutation({ mutationFn: () => api(`/api/admin/users/${reset!.id}/password`, { method: "POST", body: { password } }),
    onSuccess: () => { setReset(null); setPassword(""); } });
  const open = (id: number) => { setCurrentOrg(id); window.location.href = "/app"; };
  return (
    <>
      <PageHeader title="Clients" subtitle="Crée un espace par entreprise cliente, choisis son plan, suspends ou supprime-le."
        actions={<Button onClick={() => setCreating(true)}><Plus className="size-4" />Nouveau client</Button>} />
      <ErrorBox error={q.error || update.error} />
      {q.isLoading ? <Spinner /> : <div className="grid gap-4 lg:grid-cols-2">{q.data?.orgs.map((o) => (
        <Card key={o.id} title={<span className="flex items-center gap-2"><Building2 className="size-4 text-zinc-400" />{o.name}
          {!o.active && <span className="rounded bg-zinc-100 px-1.5 py-0.5 text-xs font-normal text-zinc-600">suspendu</span>}</span>}
          action={<Button size="sm" variant="ghost" onClick={() => open(o.id)}><ExternalLink className="size-4" />Ouvrir l'espace</Button>}>
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Plan"><Select value={o.plan} onChange={(e) => update.mutate({ id: o.id, plan: e.target.value })}>
              {Object.entries(plans.data ?? {}).map(([k, p]) => <option key={k} value={k}>{p.label} · {mad(p.price_mad)}/mois · {p.monitors} services</option>)}</Select></Field>
            <div className="text-sm"><div className="font-medium text-zinc-800">Identifiant</div><div className="mt-2 font-mono text-zinc-600">{o.slug}</div>
              <div className="mt-1 text-xs text-zinc-500">Créé le {dateTime(o.created)}</div></div>
          </div>
          <h3 className="mt-5 text-xs font-medium uppercase tracking-wide text-zinc-500">Utilisateurs</h3>
          <ul className="mt-2 divide-y divide-zinc-100 text-sm">{o.users.map((u) => (
            <li key={u.id} className="flex items-center gap-3 py-2"><span className="min-w-0 flex-1 truncate">{u.email}</span><SignInBadges u={u} />
              <span className="text-zinc-500">{u.role === "admin" ? "Admin" : "Lecture"}</span><span className="hidden w-28 text-right text-zinc-500 sm:block">{ago(u.last_login)}</span>
              <Button size="sm" variant="ghost" aria-label={`Nouveau mot de passe pour ${u.email}`} onClick={() => setReset({ id: u.id, email: u.email })}><KeyRound className="size-4" /></Button></li>))}</ul>
          <div className="mt-4 flex justify-end gap-2">
            <Button size="sm" variant="secondary" onClick={() => update.mutate({ id: o.id, active: !o.active })}>{o.active ? "Suspendre" : "Réactiver"}</Button>
            <Button size="sm" variant="danger" onClick={() => setRemoving(o)}><Trash2 className="size-4" />Supprimer</Button>
          </div>
        </Card>))}</div>}
      <Modal open={creating} title="Nouveau client" onClose={() => setCreating(false)}>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate(); }}>
          <Field label="Entreprise"><Input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} placeholder="Banque Exemple" /></Field>
          <Field label="Plan"><Select value={form.plan} onChange={(e) => setForm({ ...form, plan: e.target.value })}>
            {Object.entries(plans.data ?? {}).map(([k, p]) => <option key={k} value={k}>{p.label} · {mad(p.price_mad)}/mois</option>)}</Select></Field>
          <Field label="E-mail de l'administrateur"><Input type="email" required value={form.admin_email} onChange={(e) => setForm({ ...form, admin_email: e.target.value })} /></Field>
          <Field label="Nom"><Input value={form.admin_name} onChange={(e) => setForm({ ...form, admin_name: e.target.value })} /></Field>
          <Field label="Mot de passe provisoire" hint="10 caractères minimum, à transmettre par un canal sûr."><Input required minLength={10} value={form.admin_password} onChange={(e) => setForm({ ...form, admin_password: e.target.value })} /></Field>
          <ErrorBox error={create.error} />
          <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setCreating(false)}>Annuler</Button><Button type="submit" loading={create.isPending}>Créer</Button></div>
        </form>
      </Modal>
      <Modal open={!!removing} title={`Supprimer ${removing?.name} ?`} onClose={() => setRemoving(null)}>
        <p className="text-sm text-zinc-600">Les services, l'historique, les utilisateurs et les réglages de ce client seront effacés définitivement. Tape <strong className="font-mono">{removing?.slug}</strong> pour confirmer.</p>
        <Input className="mt-3" value={confirm} onChange={(e) => setConfirm(e.target.value)} aria-label="Identifiant du client" />
        <div className="mt-3"><ErrorBox error={remove.error} /></div>
        <div className="mt-4 flex justify-end gap-2"><Button variant="secondary" onClick={() => setRemoving(null)}>Annuler</Button>
          <Button variant="danger" disabled={confirm !== removing?.slug} loading={remove.isPending} onClick={() => removing && remove.mutate(removing)}>Supprimer définitivement</Button></div>
      </Modal>
      <Modal open={!!reset} title={`Nouveau mot de passe pour ${reset?.email}`} onClose={() => setReset(null)}>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); resetPw.mutate(); }}>
          <Field label="Mot de passe provisoire" hint="Ses sessions ouvertes seront fermées."><Input required minLength={10} value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          <ErrorBox error={resetPw.error} />
          <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setReset(null)}>Annuler</Button><Button type="submit" loading={resetPw.isPending}>Changer</Button></div>
        </form>
      </Modal>
    </>
  );
}
