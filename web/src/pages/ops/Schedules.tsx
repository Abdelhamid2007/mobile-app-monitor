import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, CalendarClock, Pause, Pencil, Play, Plus, Trash2 } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { CampaignForm, campaignSize, fromInputs, usePersonas, type Campaign } from "../../components/CampaignForm";
import { ScheduleFields, cadenceLabel, type When } from "../../components/ScheduleFields";
import { Button, Card, Empty, ErrorBox, Field, Modal, PageHeader, Select, Spinner } from "../../components/ui";
import { api, type Schedule } from "../../lib/api";
import { ago, dateTime } from "../../lib/format";
import type { Overview } from "../admin/types";

export default function Schedules() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["schedules"], queryFn: () => api<{ schedules: Schedule[]; timezone: string }>("/api/ops/schedules"), refetchInterval: 30_000 });
  const personas = usePersonas();
  const orgs = useQuery({ queryKey: ["admin-overview"], queryFn: () => api<Overview>("/api/admin/overview") });
  const [edit, setEdit] = useState<{ id: number; when: When; c: Campaign; org: string; active: boolean } | null>(null);
  const [removing, setRemoving] = useState<Schedule | null>(null);
  const refresh = () => qc.invalidateQueries({ queryKey: ["schedules"] });
  const body = (s: { when: When; c: Campaign; org: string; active: boolean }) => ({ ...s.when, active: s.active, org_id: s.org ? Number(s.org) : null, inputs: s.c });
  const save = useMutation({ mutationFn: () => api(`/api/ops/schedules/${edit!.id}`, { method: "PUT", body: body(edit!) }), onSuccess: () => { setEdit(null); refresh(); } });
  const toggle = useMutation({ mutationFn: (s: Schedule) => api(`/api/ops/schedules/${s.id}`, { method: "PUT", body: body({ when: s, c: fromInputs(s.inputs), org: s.org_id ? String(s.org_id) : "", active: !s.active }) }), onSuccess: refresh });
  const runNow = useMutation({ mutationFn: (id: number) => api(`/api/ops/schedules/${id}/run`, { method: "POST" }), onSuccess: () => { refresh(); qc.invalidateQueries({ queryKey: ["runs"] }); } });
  const remove = useMutation({ mutationFn: (id: number) => api(`/api/ops/schedules/${id}`, { method: "DELETE" }), onSuccess: () => { setRemoving(null); refresh(); } });
  const who = (s: Schedule) => (["android", "ios", "web"] as const).map((p) => { const v = s.inputs[`${p}_personas`]; return v && v !== "none" ? `${v.split(",").length} ${p}` : null; }).filter(Boolean).join(" · ");
  return (
    <>
      <PageHeader title="Planning" subtitle={`Campagnes de tests IA lancées automatiquement, à l'heure du Maroc (${q.data?.timezone ?? "Africa/Casablanca"}). Les sites et scénarios, eux, sont vérifiés en continu selon leur intervalle.`}
        actions={<Link to="/admin/tests"><Button><Plus className="size-4" />Programmer une campagne</Button></Link>} />
      <ErrorBox error={q.error || toggle.error || runNow.error} />
      {runNow.isSuccess && <p className="mb-4 text-sm text-[#006c10]">Campagne lancée. Suis-la dans « Runners ».</p>}
      {q.isLoading ? <Spinner /> : !q.data?.schedules.length ? <Empty icon={<CalendarClock className="size-6" />} title="Rien de programmé">Programme une campagne depuis « Lancer des tests IA » en choisissant « Programmer ».</Empty> :
        <Card padded={false}><ul className="divide-y divide-zinc-100">{q.data.schedules.map((s) => (
          <li key={s.id} className="flex flex-wrap items-center gap-x-4 gap-y-2 px-5 py-4">
            <div className="min-w-0 flex-1">
              <div className="flex items-center gap-2"><span className="font-medium text-zinc-900">{s.name}</span>
                {!s.active && <span className="rounded bg-zinc-100 px-1.5 py-0.5 text-xs text-zinc-600">en pause</span>}</div>
              <div className="mt-0.5 text-sm text-zinc-600">{cadenceLabel(s)} · {who(s)} · {s.org ?? "interne"}</div>
              <div className="mt-0.5 text-xs text-zinc-500">{s.active ? `Prochaine : ${dateTime(s.next_run)}` : "Aucune exécution prévue"} · dernière : {ago(s.last_run)}</div>
              {s.last_error && <div className="mt-1 flex items-center gap-1 text-xs text-red-700"><AlertTriangle className="size-3.5" />{s.last_error}</div>}
            </div>
            <div className="flex gap-1.5">
              <Button size="sm" variant="secondary" loading={runNow.isPending && runNow.variables === s.id} onClick={() => runNow.mutate(s.id)}><Play className="size-4" />Lancer</Button>
              <Button size="sm" variant="ghost" onClick={() => toggle.mutate(s)} aria-label={s.active ? "Mettre en pause" : "Réactiver"}>{s.active ? <Pause className="size-4" /> : <CalendarClock className="size-4" />}</Button>
              <Button size="sm" variant="ghost" aria-label="Modifier" onClick={() => setEdit({ id: s.id, when: { name: s.name, cadence: s.cadence, hour: s.hour, minute: s.minute, weekday: s.weekday }, c: fromInputs(s.inputs), org: s.org_id ? String(s.org_id) : "", active: s.active })}><Pencil className="size-4" /></Button>
              <Button size="sm" variant="ghost" aria-label="Supprimer" onClick={() => setRemoving(s)}><Trash2 className="size-4" /></Button>
            </div>
          </li>))}</ul></Card>}
      <Modal xl open={!!edit} title="Modifier la programmation" onClose={() => setEdit(null)}>
        {edit && <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); save.mutate(); }}>
          <ScheduleFields value={edit.when} onChange={(when) => setEdit({ ...edit, when })} />
          <Field label="Client concerné"><Select value={edit.org} onChange={(e) => setEdit({ ...edit, org: e.target.value })}>
            <option value="">Aucun (test interne)</option>{orgs.data?.clients.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</Select></Field>
          <CampaignForm value={edit.c} onChange={(c) => setEdit({ ...edit, c })} personas={personas.data?.personas ?? []} />
          <ErrorBox error={save.error} />
          <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setEdit(null)}>Annuler</Button>
            <Button type="submit" disabled={!campaignSize(edit.c)} loading={save.isPending}>Enregistrer</Button></div>
        </form>}
      </Modal>
      <Modal open={!!removing} title={`Supprimer « ${removing?.name} » ?`} onClose={() => setRemoving(null)}>
        <p className="text-sm text-zinc-600">Les campagnes déjà lancées restent dans les résultats.</p>
        <div className="mt-4 flex justify-end gap-2"><Button variant="secondary" onClick={() => setRemoving(null)}>Annuler</Button>
          <Button variant="danger" loading={remove.isPending} onClick={() => removing && remove.mutate(removing.id)}>Supprimer</Button></div>
      </Modal>
    </>
  );
}
