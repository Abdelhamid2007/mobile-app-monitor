import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Globe, Plus } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { Button, Card, Empty, ErrorBox, Field, Input, Modal, PageHeader, Spinner } from "../../components/ui";
import { canEdit, scoped, type RumProject } from "../../lib/api";
import { useSession } from "../../lib/session";

export const splitDomains = (s: string) => s.split(/[\s,;]+/).map((d) => d.trim()).filter(Boolean);

export function ProjectForm({ initial, onDone }: { initial?: RumProject; onDone: (p: RumProject) => void }) {
  const qc = useQueryClient();
  const [name, setName] = useState(initial?.name || "");
  const [domains, setDomains] = useState((initial?.allowed_domains || []).join(", "));
  const save = useMutation({
    mutationFn: () => initial
      ? scoped<RumProject>(`/api/projects/${initial.id}`, "PUT", { name, allowed_domains: splitDomains(domains) })
      : scoped<RumProject>("/api/projects", "POST", { name, allowed_domains: splitDomains(domains) }),
    onSuccess: (p) => { qc.invalidateQueries({ queryKey: ["rum-projects"] }); qc.invalidateQueries({ queryKey: ["rum-project", String(p.id)] }); onDone(p); },
  });
  return (
    <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
      <Field label="Nom"><Input value={name} onChange={(e) => setName(e.target.value)} placeholder="Boutique en ligne" required /></Field>
      <Field label="Domaines autorisés" hint="Séparés par des virgules. *.boutique.ma accepte tous les sous-domaines. Les envois des autres domaines sont rejetés (ERR_DOMAIN).">
        <Input value={domains} onChange={(e) => setDomains(e.target.value)} placeholder="boutique.ma, www.boutique.ma" required /></Field>
      <ErrorBox error={save.error} />
      <div className="flex justify-end"><Button type="submit" loading={save.isPending}>{initial ? "Enregistrer" : "Créer le projet"}</Button></div>
    </form>
  );
}

export default function Projects() {
  const { me } = useSession();
  const navigate = useNavigate();
  const [creating, setCreating] = useState(false);
  const q = useQuery({ queryKey: ["rum-projects"], queryFn: () => scoped<{ projects: RumProject[] }>("/api/projects") });
  const edit = canEdit(me?.role);
  return (
    <>
      <PageHeader title="Projets RUM" subtitle="Ce que vivent les vrais visiteurs de vos sites : chargement, clics, appels API et erreurs."
        actions={edit && <Button onClick={() => setCreating(true)}><Plus className="size-4" />Nouveau projet</Button>} />
      <ErrorBox error={q.error} />
      {q.isLoading ? <Spinner /> : !q.data?.projects.length ? (
        <Empty icon={<Globe className="size-6" />} title="Aucun projet RUM">
          Créez un projet, puis ajoutez une ligne de script à votre site pour mesurer l'expérience de vos visiteurs.
        </Empty>
      ) : (
        <Card padded={false}>
          <div className="overflow-x-auto"><table className="w-full text-sm">
            <thead className="text-left text-xs uppercase tracking-wide text-zinc-500"><tr className="border-b border-zinc-100">
              <th className="px-5 py-2.5 font-medium">Projet</th><th className="px-3 py-2.5 font-medium">Domaines</th>
              <th className="px-3 py-2.5 text-right font-medium">Sessions 24 h</th><th className="px-5 py-2.5 text-right font-medium">Événements 24 h</th></tr></thead>
            <tbody className="divide-y divide-zinc-100 tabular-nums">{q.data.projects.map((p) => (
              <tr key={p.id} className="hover:bg-zinc-50">
                <td className="px-5 py-2.5"><Link className="font-medium hover:underline" to={`/app/rum/${p.id}`}>{p.name}</Link></td>
                <td className="px-3 py-2.5 text-zinc-600">{p.allowed_domains.join(", ")}</td>
                <td className="px-3 py-2.5 text-right">{(p.sessions_24h ?? 0).toLocaleString("fr-FR")}</td>
                <td className="px-5 py-2.5 text-right">{(p.events_24h ?? 0).toLocaleString("fr-FR")}</td></tr>))}</tbody>
          </table></div>
        </Card>
      )}
      <Modal open={creating} title="Nouveau projet RUM" onClose={() => setCreating(false)}>
        <ProjectForm onDone={(p) => { setCreating(false); navigate(`/app/rum/${p.id}`); }} />
      </Modal>
    </>
  );
}
