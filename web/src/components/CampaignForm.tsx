import { useQuery } from "@tanstack/react-query";
import { Globe, Smartphone, Tablet } from "lucide-react";
import { Field, Input, Select } from "./ui";
import { api, type CampaignInputs } from "../lib/api";

export interface Persona { id: string; platform: "android" | "ios" | "web"; locale: string; device: string; goal: string }
export interface Campaign { android: string[]; ios: string[]; web: string[]; brief: string; web_url: string; source_repo: string; app_id: string }
export const BLANK_CAMPAIGN: Campaign = { android: [], ios: [], web: [], brief: "briefs/fr.md", web_url: "", source_repo: "", app_id: "" };
const split = (v: string) => (!v || v === "none" ? [] : v.split(","));
export const fromInputs = (i: CampaignInputs): Campaign => ({ android: split(i.android_personas), ios: split(i.ios_personas), web: split(i.web_personas),
  brief: i.brief, web_url: i.web_url ?? "", source_repo: i.source_repo ?? "", app_id: i.app_id ?? "" });
export const campaignSize = (c: Campaign) => c.android.length + c.ios.length + c.web.length;

const PLATFORMS = [
  { key: "android", label: "Android", Icon: Smartphone },
  { key: "ios", label: "iOS", Icon: Tablet },
  { key: "web", label: "Web (navigateur mobile)", Icon: Globe },
] as const;
export const BRIEFS = [
  { value: "AGENT_BRIEF.md", label: "Brief standard (anglais)" },
  { value: "briefs/fr.md", label: "Brief en français (marché marocain)" },
  { value: "briefs/improve.md", label: "Idées d'amélioration" },
];

export function usePersonas() {
  return useQuery({ queryKey: ["admin-tests"], queryFn: () => api<{ personas: Persona[]; github_error: string; repo: string }>("/api/admin/tests"), staleTime: 30_000 });
}

// Personas to run, per platform, and what to test
export function CampaignForm({ value, onChange, personas }: { value: Campaign; onChange: (c: Campaign) => void; personas: Persona[] }) {
  const toggle = (k: "android" | "ios" | "web", id: string) => onChange({ ...value, [k]: value[k].includes(id) ? value[k].filter((x) => x !== id) : [...value[k], id] });
  return (
    <div className="space-y-5">
      {PLATFORMS.map(({ key, label, Icon }) => {
        const list = personas.filter((p) => p.platform === key);
        if (!list.length) return null;
        const all = value[key].length === list.length;
        return (
          <fieldset key={key}>
            <legend className="flex items-center gap-2 text-sm font-medium text-zinc-800"><Icon className="size-4 text-zinc-400" />{label}
              <span className="text-xs font-normal text-zinc-500">{value[key].length}/{list.length}</span>
              <button type="button" className="ml-1 text-xs font-normal text-brand-700 hover:underline" onClick={() => onChange({ ...value, [key]: all ? [] : list.map((p) => p.id) })}>{all ? "Aucun" : "Tous"}</button></legend>
            <div className="mt-2 grid gap-2 sm:grid-cols-2">{list.map((p) => {
              const on = value[key].includes(p.id);
              return (
                <label key={p.id} className={`flex cursor-pointer gap-3 rounded-lg p-3 text-sm ring-1 transition ${on ? "bg-brand-50 ring-brand-500" : "ring-zinc-200 hover:bg-zinc-50"}`}>
                  <input type="checkbox" className="mt-0.5 accent-brand-700" checked={on} onChange={() => toggle(key, p.id)} />
                  <span className="min-w-0"><span className="font-medium capitalize text-zinc-900">{p.id}</span> <span className="text-xs text-zinc-500">{p.locale} · {p.device}</span>
                    <span className="mt-0.5 line-clamp-2 block text-xs text-zinc-600">{p.goal}</span></span>
                </label>);
            })}</div>
          </fieldset>);
      })}
      <div className="grid gap-4 sm:grid-cols-2">
        <Field label="Brief"><Select value={value.brief} onChange={(e) => onChange({ ...value, brief: e.target.value })}>{BRIEFS.map((b) => <option key={b.value} value={b.value}>{b.label}</option>)}</Select></Field>
        <Field label="Adresse web" hint="Obligatoire pour les personas web."><Input type="url" placeholder="https://app.exemple.ma" value={value.web_url} onChange={(e) => onChange({ ...value, web_url: e.target.value })} /></Field>
        <Field label="Dépôt source" hint="owner/nom, si l'app doit être compilée."><Input placeholder="owner/app" value={value.source_repo} onChange={(e) => onChange({ ...value, source_repo: e.target.value })} /></Field>
        <Field label="Identifiant de l'app" hint="Ex. ma.banque.mobile"><Input value={value.app_id} onChange={(e) => onChange({ ...value, app_id: e.target.value })} /></Field>
      </div>
    </div>
  );
}
