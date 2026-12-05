import { useMutation } from "@tanstack/react-query";
import { useState } from "react";
import { CertsCard, PasskeysCard } from "../components/security";
import { Button, Card, ErrorBox, Field, Input, PageHeader } from "../components/ui";
import { api, isStaff } from "../lib/api";
import { useSession } from "../lib/session";

export default function Account() {
  const { me } = useSession();
  const [current, setCurrent] = useState(""); const [next, setNext] = useState("");
  const save = useMutation({ mutationFn: () => api("/api/me/password", { method: "POST", body: { current, new: next } }), onSuccess: () => { setCurrent(""); setNext(""); } });
  return (
    <div className="max-w-3xl space-y-6">
      <PageHeader title="Mon compte" subtitle={me?.email} />
      <PasskeysCard />
      {isStaff(me?.role) && <CertsCard />}
      <Card title="Changer de mot de passe">
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <Field label="Mot de passe actuel"><Input type="password" autoComplete="current-password" required value={current} onChange={(e) => setCurrent(e.target.value)} /></Field>
          <Field label="Nouveau mot de passe" hint="10 caractères minimum. Tes autres sessions seront fermées."><Input type="password" autoComplete="new-password" required minLength={10} value={next} onChange={(e) => setNext(e.target.value)} /></Field>
          <ErrorBox error={save.error} />{save.isSuccess && <p role="status" className="text-sm text-[#006c10]">Mot de passe changé.</p>}
          <Button type="submit" loading={save.isPending}>Enregistrer</Button>
        </form>
      </Card>
    </div>
  );
}
