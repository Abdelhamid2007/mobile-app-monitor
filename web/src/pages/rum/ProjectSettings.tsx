import { useMutation, useQueryClient } from "@tanstack/react-query";
import { Copy, KeyRound, Trash2 } from "lucide-react";
import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { Button, Card, ErrorBox, Spinner } from "../../components/ui";
import { canEdit, scoped, type RumProject } from "../../lib/api";
import { useSession } from "../../lib/session";
import { ProjectForm } from "./Projects";
import { useProject } from "./ProjectLayout";

export default function ProjectSettings() {
  const { me } = useSession();
  const q = useProject();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [copied, setCopied] = useState(false);
  const p = q.data;
  const rotate = useMutation({ mutationFn: () => scoped<RumProject>(`/api/projects/${p!.id}/key`, "POST"),
    onSuccess: (np) => qc.setQueryData(["rum-project", String(np.id)], np) });
  const remove = useMutation({ mutationFn: () => scoped(`/api/projects/${p!.id}`, "DELETE"),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["rum-projects"] }); navigate("/app/rum"); } });
  if (!p) return <Spinner />;
  const snippet = `<script src="${window.location.origin}/rum/v1/rum.js"></script>\n<script>\n  MAMRum.init({ key: "${p.api_key}", endpoint: "${window.location.origin}", release: "1.0.0" });\n  // après la connexion : MAMRum.setUser("id-client"); à la déconnexion : MAMRum.logout();\n</script>`;
  const edit = canEdit(me?.role);
  return (
    <div className="grid gap-6 xl:grid-cols-2">
      <Card title="Installation" action={<Button size="sm" variant="secondary" onClick={() => { navigator.clipboard.writeText(snippet); setCopied(true); }}>
        <Copy className="size-4" />{copied ? "Copié" : "Copier"}</Button>}>
        <p className="mb-3 text-sm text-zinc-600">Collez ces lignes dans le &lt;head&gt; de chaque page de votre site.</p>
        <pre className="overflow-x-auto rounded-lg bg-zinc-900 p-4 text-xs text-zinc-100">{snippet}</pre>
        <p className="mt-3 text-xs text-zinc-500">Limite : {p.rate_per_min.toLocaleString("fr-FR")} événements par minute (pics jusqu'à {p.burst}). Au-delà, les envois sont rejetés (ERR_RATE_LIMIT).</p>
      </Card>
      {edit && <Card title="Réglages">
        <ProjectForm initial={p} onDone={() => {}} />
        <div className="mt-6 flex flex-wrap gap-2 border-t border-zinc-100 pt-4">
          <Button variant="secondary" loading={rotate.isPending} onClick={() => confirm("La clé actuelle cessera de fonctionner immédiatement. Continuer ?") && rotate.mutate()}>
            <KeyRound className="size-4" />Changer la clé</Button>
          <Button variant="danger" loading={remove.isPending} onClick={() => confirm(`Supprimer « ${p.name} » et toutes ses données ?`) && remove.mutate()}>
            <Trash2 className="size-4" />Supprimer le projet</Button>
        </div>
        <ErrorBox error={rotate.error || remove.error} />
      </Card>}
    </div>
  );
}
