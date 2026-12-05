import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, ChevronRight, Play } from "lucide-react";
import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import { BLANK_CAMPAIGN, CampaignForm, campaignSize, usePersonas, type Campaign } from "../../components/CampaignForm";
import { BLANK_WHEN, ScheduleFields, type When } from "../../components/ScheduleFields";
import { Button, Card, ErrorBox, Field, PageHeader, Segmented, Select, Spinner } from "../../components/ui";
import { api, type CampaignInputs } from "../../lib/api";
import { dateTime } from "../../lib/format";
import type { Overview } from "./types";

interface Launch { id: number; ts: number; org: string | null; schedule: string | null; run_id: number | null; inputs: CampaignInputs }

export default function AdminTests() {
  const qc = useQueryClient();
  const navigate = useNavigate();
  const personas = usePersonas();
  const orgs = useQuery({ queryKey: ["admin-overview"], queryFn: () => api<Overview>("/api/admin/overview") });
  const launches = useQuery({ queryKey: ["runs"], queryFn: () => api<{ launches: Launch[] }>("/api/runs"), refetchInterval: 20_000 });
  const [c, setC] = useState<Campaign>(BLANK_CAMPAIGN);
  const [org, setOrg] = useState("");
  const [mode, setMode] = useState<"now" | "schedule">("now");
  const [when, setWhen] = useState<When>(BLANK_WHEN);
  const orgId = org ? Number(org) : null;
  const start = useMutation({
    mutationFn: () => mode === "now"
      ? api("/api/admin/tests", { method: "POST", body: { ...c, org_id: orgId } })
      : api("/api/ops/schedules", { method: "POST", body: { ...when, org_id: orgId, inputs: c } }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["runs"] }); if (mode === "schedule") navigate("/admin/schedules"); else setC(BLANK_CAMPAIGN); },
  });
  const n = campaignSize(c);
  const ghError = personas.data?.github_error;
  return (
    <>
      <PageHeader title="Lancer des tests IA" subtitle={<>Des testeurs IA (personas) utilisent l'application sur de vrais émulateurs Android, simulateurs iOS ou navigateurs mobiles, sur les runners GitHub{personas.data ? <> de <span className="font-mono">{personas.data.repo}</span></> : null}.</>} />
      {ghError && <div className="mb-4 rounded-lg bg-amber-50 p-3 text-sm text-amber-900 ring-1 ring-amber-200">{ghError} Les lancements sont désactivés tant que le jeton n'est pas configuré.</div>}
      {personas.isLoading ? <Spinner /> : <div className="grid gap-6 xl:grid-cols-5">
        <Card title="Nouvelle campagne" className="xl:col-span-3">
          <form className="space-y-5" onSubmit={(e) => { e.preventDefault(); start.mutate(); }}>
            <CampaignForm value={c} onChange={setC} personas={personas.data?.personas ?? []} />
            <Field label="Client concerné" hint="Le client voit alors les résultats dans son espace."><Select value={org} onChange={(e) => setOrg(e.target.value)}>
              <option value="">Aucun (test interne)</option>{orgs.data?.clients.map((o) => <option key={o.id} value={o.id}>{o.name}</option>)}</Select></Field>
            <div className="border-t border-zinc-100 pt-5">
              <Segmented value={mode} onChange={setMode} options={[{ value: "now", label: "Lancer maintenant" }, { value: "schedule", label: "Programmer" }]} />
              {mode === "schedule" && <div className="mt-4"><ScheduleFields value={when} onChange={setWhen} /></div>}
            </div>
            <ErrorBox error={start.error} />
            {start.isSuccess && mode === "now" && <p className="text-sm text-[#006c10]">Campagne lancée. Elle apparaît dans les runners dans quelques secondes.</p>}
            <div className="flex items-center justify-end gap-3"><span className="text-sm text-zinc-500">{n} persona{n > 1 ? "s" : ""}</span>
              <Button type="submit" disabled={!n || !!ghError} loading={start.isPending}>{mode === "now" ? <><Play className="size-4" />Lancer</> : <><CalendarClock className="size-4" />Programmer</>}</Button></div>
          </form>
        </Card>
        <Card title="Derniers lancements" padded={false} className="xl:col-span-2 self-start">
          {!launches.data?.launches.length ? <p className="p-5 text-sm text-zinc-500">Aucun lancement depuis cette application.</p> :
            <ul className="divide-y divide-zinc-100 text-sm">{launches.data.launches.map((t) => {
              const who = ["android", "ios", "web"].map((p) => { const v = t.inputs[`${p}_personas` as keyof CampaignInputs]; return v && v !== "none" ? `${p} : ${v}` : null; }).filter(Boolean).join(" · ");
              const body = <><div className="flex justify-between gap-2"><span className="font-medium text-zinc-900">{t.org ?? "Interne"}{t.schedule && <span className="font-normal text-zinc-500"> · {t.schedule}</span>}</span>
                <span className="text-xs text-zinc-500">{dateTime(t.ts)}</span></div><div className="mt-1 truncate text-xs text-zinc-600">{who}</div></>;
              return <li key={t.id}>{t.run_id ? <Link to={`/admin/runs/${t.run_id}`} className="flex items-center gap-2 px-5 py-3 hover:bg-zinc-50"><div className="min-w-0 flex-1">{body}</div><ChevronRight className="size-4 text-zinc-400" /></Link>
                : <div className="px-5 py-3">{body}<div className="mt-1 text-xs text-zinc-400">En attente du runner…</div></div>}</li>;
            })}</ul>}
        </Card>
      </div>}
    </>
  );
}
