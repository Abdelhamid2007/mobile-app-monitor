import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { CertsCard, SignInBadges } from "../../components/security";
import { Button, Card, ErrorBox, Field, Input, Modal, PageHeader, Select, Spinner } from "../../components/ui";
import { api, type Member } from "../../lib/api";
import { ago } from "../../lib/format";
import { useSession } from "../../lib/session";

const ROLES = [
  { role: "owner", label: "Propriétaire", can: "Tout : clients, plans, comptes, équipe plateforme, plus tout ce que fait un exploitant." },
  { role: "operator", label: "Exploitant", can: "Runners, lancement et planning des tests IA, résultats, journal, et l'espace de chaque client avec les droits d'un administrateur. Ne crée ni ne supprime de client, ne change ni plan ni mot de passe." },
  { role: "admin", label: "Administrateur client", can: "Dans son entreprise : services, scénarios et scripts, alertes, page d'état, équipe ; voit les tests IA partagés." },
  { role: "member", label: "Lecteur client", can: "Dans son entreprise : consulte, lance une vérification ; ne modifie rien." },
];

export default function Staff() {
  const { me } = useSession();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["staff"], queryFn: () => api<{ users: Member[] }>("/api/admin/staff") });
  const [f, setF] = useState<{ email: string; name: string; role: string; password: string } | null>(null);
  const add = useMutation({ mutationFn: () => api("/api/admin/staff", { method: "POST", body: f }), onSuccess: () => { setF(null); qc.invalidateQueries({ queryKey: ["staff"] }); } });
  const remove = useMutation({ mutationFn: (id: number) => api(`/api/admin/staff/${id}`, { method: "DELETE" }), onSuccess: () => qc.invalidateQueries({ queryKey: ["staff"] }) });
  return (
    <>
      <PageHeader title="Équipe plateforme" subtitle="Les personnes qui exploitent la plateforme. Les comptes des clients se gèrent dans « Clients »."
        actions={<Button onClick={() => setF({ email: "", name: "", role: "operator", password: "" })}><Plus className="size-4" />Ajouter</Button>} />
      <ErrorBox error={q.error || remove.error} />
      <div className="grid gap-6 lg:grid-cols-5">
        <Card padded={false} className="lg:col-span-3 self-start">{q.isLoading ? <Spinner /> : <ul className="divide-y divide-zinc-100 text-sm">{q.data?.users.map((u) => (
          <li key={u.id} className="flex items-center gap-3 px-5 py-3"><div className="min-w-0 flex-1"><div className="truncate font-medium text-zinc-900">{u.email}</div><div className="text-xs text-zinc-500">{u.name || "—"} · connecté {ago(u.last_login)}</div><div className="mt-1"><SignInBadges u={u} /></div></div>
            <span className="text-zinc-600">{ROLES.find((r) => r.role === u.role)?.label}</span>
            {u.id !== me?.id && <Button size="sm" variant="ghost" aria-label={`Supprimer ${u.email}`} onClick={() => remove.mutate(u.id)}><Trash2 className="size-4" /></Button>}</li>))}</ul>}</Card>
        <Card title="Qui peut faire quoi" className="lg:col-span-2">
          <dl className="space-y-3 text-sm">{ROLES.map((r) => <div key={r.role}><dt className="font-medium text-zinc-900">{r.label}</dt><dd className="text-zinc-600">{r.can}</dd></div>)}</dl>
        </Card>
      </div>
      {q.data && <div className="mt-6"><CertsCard members={q.data.users} /></div>}
      <Modal open={!!f} title="Ajouter à l'équipe plateforme" onClose={() => setF(null)}>
        {f && <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
          <Field label="E-mail"><Input type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="Nom"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Rôle"><Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="operator">Exploitant</option><option value="owner">Propriétaire</option></Select></Field>
          <Field label="Mot de passe provisoire" hint="10 caractères minimum."><Input required minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
          <ErrorBox error={add.error} />
          <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setF(null)}>Annuler</Button><Button type="submit" loading={add.isPending}>Ajouter</Button></div>
        </form>}
      </Modal>
    </>
  );
}
