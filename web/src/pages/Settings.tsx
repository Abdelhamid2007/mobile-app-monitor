import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ExternalLink, Mail, MessageCircle, Save } from "lucide-react";
import { useEffect, useState } from "react";
import { Button, Card, ErrorBox, Field, Input, PageHeader, Spinner, TextArea } from "../components/ui";
import { scoped, type Settings } from "../lib/api";
import { useSession } from "../lib/session";

const lines = (s: string) => s.split(/[\n,;]+/).map((x) => x.trim()).filter(Boolean);

export default function SettingsPage() {
  const { me } = useSession();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["settings"], queryFn: () => scoped<Settings>("/api/settings") });
  const [emails, setEmails] = useState(""); const [phones, setPhones] = useState("");
  const [n, setN] = useState(2); const [pub, setPub] = useState(false);
  useEffect(() => { if (q.data) { setEmails(q.data.email_to.join("\n")); setPhones(q.data.whatsapp_to.join("\n")); setN(q.data.failures_before_alert); setPub(q.data.status_page_public); } }, [q.data]);
  const save = useMutation({ mutationFn: () => scoped<Settings>("/api/settings", "PUT", { email_to: lines(emails), whatsapp_to: lines(phones), failures_before_alert: n, status_page_public: pub }),
    onSuccess: (d) => qc.setQueryData(["settings"], d) });
  if (q.isLoading) return <Spinner />;
  if (q.error) return <ErrorBox error={q.error} />;
  const s = q.data!;
  const readOnly = me?.role === "member";
  const statusUrl = `${window.location.origin}/status/${s.slug}`;
  return (
    <form onSubmit={(e) => { e.preventDefault(); save.mutate(); }} className="max-w-3xl">
      <PageHeader title="Alertes et page d'état" subtitle="Qui prévenir, et quand." />
      <fieldset disabled={readOnly} className="space-y-4">
        <Card title="Déclenchement">
          <Field label="Échecs de suite avant d'alerter" hint="2 évite d'alerter pour une seule erreur réseau passagère.">
            <Input type="number" min={1} max={10} value={n} onChange={(e) => setN(Number(e.target.value))} className="w-32" /></Field>
        </Card>
        <Card title={<span className="flex items-center gap-2"><Mail className="size-4" />E-mail</span>}
          action={!s.channels.email && <span className="text-xs text-amber-700">SMTP non configuré sur le serveur</span>}>
          <Field label="Destinataires" hint="Une adresse par ligne."><TextArea rows={3} value={emails} onChange={(e) => setEmails(e.target.value)} className="font-sans" /></Field>
        </Card>
        <Card title={<span className="flex items-center gap-2"><MessageCircle className="size-4" />WhatsApp</span>}
          action={!s.channels.whatsapp && <span className="text-xs text-amber-700">WhatsApp Business non configuré sur le serveur</span>}>
          <Field label="Numéros" hint="Format international, un par ligne : +212 6XX XX XX XX"><TextArea rows={3} value={phones} onChange={(e) => setPhones(e.target.value)} className="font-sans" /></Field>
        </Card>
        <Card title="Page d'état publique">
          <label className="flex items-start gap-3 text-sm"><input type="checkbox" className="mt-0.5" checked={pub} onChange={(e) => setPub(e.target.checked)} />
            <span>Publier une page d'état pour tes utilisateurs (services, disponibilité sur 90 jours, incidents récents).<br />
              <a href={statusUrl} target="_blank" rel="noreferrer" className="inline-flex items-center gap-1 text-brand-700 underline">{statusUrl}<ExternalLink className="size-3" /></a>
              {!s.status_page_public && <span className="text-zinc-500"> (active-la et enregistre pour l'ouvrir)</span>}</span></label>
        </Card>
      </fieldset>
      <div className="mt-4 space-y-3"><ErrorBox error={save.error} />
        {save.isSuccess && <p role="status" className="text-sm text-[#006c10]">Réglages enregistrés.</p>}
        {!readOnly && <div className="flex justify-end"><Button type="submit" loading={save.isPending}><Save className="size-4" />Enregistrer</Button></div>}</div>
    </form>
  );
}
