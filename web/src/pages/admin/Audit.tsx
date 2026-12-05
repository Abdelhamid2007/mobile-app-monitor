import { useQuery } from "@tanstack/react-query";
import { ScrollText } from "lucide-react";
import { useMemo, useState } from "react";
import { Card, Empty, ErrorBox, Input, PageHeader, Spinner } from "../../components/ui";
import { api } from "../../lib/api";
import { dateTime } from "../../lib/format";

interface Event { id: number; ts: number; email: string | null; org: string | null; action: string; detail: string }

const LABELS: Record<string, string> = {
  "login": "Connexion", "login.failed": "Connexion refusée", "logout": "Déconnexion", "password.change": "Mot de passe changé",
  "monitor.create": "Service ajouté", "monitor.update": "Service modifié", "monitor.delete": "Service supprimé", "monitor.run": "Vérification manuelle",
  "settings.update": "Réglages modifiés", "team.add": "Membre ajouté", "team.remove": "Membre retiré",
  "org.create": "Client créé", "org.update": "Client modifié", "org.delete": "Client supprimé", "user.reset_password": "Mot de passe réinitialisé",
  "test.start": "Tests IA lancés", "scenario.test": "Scénario essayé", "run.collect": "Résultats IA récupérés",
  "run.cancel": "Campagne arrêtée", "run.rerun": "Campagne relancée", "run.assign": "Campagne partagée avec un client",
  "schedule.create": "Campagne programmée", "schedule.update": "Programmation modifiée", "schedule.delete": "Programmation supprimée",
  "staff.add": "Membre plateforme ajouté", "staff.remove": "Membre plateforme retiré",
  "login.passkey": "Connexion par clé d'accès", "passkey.add": "Clé d'accès ajoutée", "passkey.remove": "Clé d'accès supprimée",
  "security.password_login": "Connexion par mot de passe (oui/non)", "cert.create": "Certificat client créé", "cert.revoke": "Certificat client révoqué",
};

export default function AdminAudit() {
  const q = useQuery({ queryKey: ["admin-audit"], queryFn: () => api<{ events: Event[] }>("/api/admin/audit") });
  const [search, setSearch] = useState("");
  const rows = useMemo(() => {
    const s = search.trim().toLowerCase();
    return (q.data?.events ?? []).filter((e) => !s || [e.email, e.org, e.action, LABELS[e.action], e.detail].some((v) => v?.toLowerCase().includes(s)));
  }, [q.data, search]);
  return (
    <>
      <PageHeader title="Journal d'activité" subtitle="Les 200 dernières actions sur la plateforme : connexions, changements de services, clients et lancements de tests."
        actions={<Input type="search" placeholder="Filtrer…" value={search} onChange={(e) => setSearch(e.target.value)} className="w-56" />} />
      <ErrorBox error={q.error} />
      {q.isLoading ? <Spinner /> : !rows.length ? <Empty icon={<ScrollText className="size-6" />} title="Rien à afficher" /> :
        <Card padded={false}><div className="overflow-x-auto"><table className="w-full text-left text-sm">
          <thead className="border-b border-zinc-100 text-xs uppercase tracking-wide text-zinc-500"><tr>
            <th className="px-5 py-3 font-medium">Date</th><th className="px-5 py-3 font-medium">Action</th><th className="px-5 py-3 font-medium">Utilisateur</th>
            <th className="px-5 py-3 font-medium">Client</th><th className="px-5 py-3 font-medium">Détail</th></tr></thead>
          <tbody className="divide-y divide-zinc-100">{rows.map((e) => (
            <tr key={e.id} className="hover:bg-zinc-50"><td className="whitespace-nowrap px-5 py-2.5 tabular-nums text-zinc-600">{dateTime(e.ts)}</td>
              <td className="whitespace-nowrap px-5 py-2.5 font-medium text-zinc-900">{LABELS[e.action] ?? e.action}</td>
              <td className="px-5 py-2.5 text-zinc-700">{e.email ?? "—"}</td><td className="px-5 py-2.5 text-zinc-700">{e.org ?? "—"}</td>
              <td className="max-w-md truncate px-5 py-2.5 font-mono text-xs text-zinc-500" title={e.detail}>{e.detail}</td></tr>))}</tbody>
        </table></div></Card>}
    </>
  );
}
