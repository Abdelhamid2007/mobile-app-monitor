import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Trash2, UserPlus } from "lucide-react";
import { useState } from "react";
import { Button, Card, ErrorBox, Field, Input, Modal, PageHeader, Select, Spinner } from "../components/ui";
import { SignInBadges } from "../components/security";
import { scoped, type Member } from "../lib/api";
import { ago } from "../lib/format";
import { useSession } from "../lib/session";

const ROLE = { owner: "Propriétaire", operator: "Exploitant", admin: "Administrateur", member: "Lecture" };

export default function Team() {
  const { me } = useSession();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["team"], queryFn: () => scoped<{ users: Member[] }>("/api/team") });
  const [open, setOpen] = useState(false);
  const [f, setF] = useState({ email: "", name: "", role: "member", password: "" });
  const add = useMutation({ mutationFn: () => scoped("/api/team", "POST", f), onSuccess: () => { setOpen(false); setF({ email: "", name: "", role: "member", password: "" }); qc.invalidateQueries({ queryKey: ["team"] }); } });
  const del = useMutation({ mutationFn: (id: number) => scoped(`/api/team/${id}`, "DELETE"), onSuccess: () => qc.invalidateQueries({ queryKey: ["team"] }) });
  const canEdit = me?.role !== "member";
  return (
    <>
      <PageHeader title="Équipe" subtitle="Les administrateurs gèrent les services et les alertes ; les membres en lecture consultent et lancent des vérifications."
        actions={canEdit && <Button onClick={() => setOpen(true)}><UserPlus className="size-4" />Ajouter</Button>} />
      {q.isLoading ? <Spinner /> : <Card padded={false}>
        <ErrorBox error={q.error || del.error} />
        <ul className="divide-y divide-zinc-100">{q.data?.users.map((u) => (
          <li key={u.id} className="flex items-center gap-4 px-5 py-3">
            <div className="flex size-9 items-center justify-center rounded-full bg-brand-100 text-sm font-semibold text-brand-800">{(u.name || u.email)[0].toUpperCase()}</div>
            <div className="min-w-0 flex-1"><div className="truncate font-medium">{u.name || u.email}</div><div className="truncate text-sm text-zinc-500">{u.email}</div></div>
            <span className="hidden md:block"><SignInBadges u={u} /></span>
            <span className="text-sm text-zinc-600">{ROLE[u.role]}</span>
            <span className="hidden w-32 text-right text-sm text-zinc-500 sm:block">{ago(u.last_login)}</span>
            {canEdit && u.id !== me?.id && <Button size="sm" variant="ghost" aria-label={`Retirer ${u.email}`} onClick={() => del.mutate(u.id)}><Trash2 className="size-4" /></Button>}
          </li>))}</ul></Card>}
      <Modal open={open} title="Ajouter un membre" onClose={() => setOpen(false)}>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
          <Field label="E-mail"><Input type="email" required value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} /></Field>
          <Field label="Nom"><Input value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} /></Field>
          <Field label="Rôle"><Select value={f.role} onChange={(e) => setF({ ...f, role: e.target.value })}><option value="member">Lecture</option><option value="admin">Administrateur</option></Select></Field>
          <Field label="Mot de passe provisoire" hint="10 caractères minimum ; à transmettre par un canal sûr, la personne pourra le changer."><Input type="text" required minLength={10} value={f.password} onChange={(e) => setF({ ...f, password: e.target.value })} /></Field>
          <ErrorBox error={add.error} />
          <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setOpen(false)}>Annuler</Button><Button type="submit" loading={add.isPending}>Ajouter</Button></div>
        </form>
      </Modal>
    </>
  );
}
