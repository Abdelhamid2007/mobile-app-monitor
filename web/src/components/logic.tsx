import { clsx } from "clsx";
import { AlertTriangle, CheckCircle2, ChevronDown, CircleDashed, Info, Loader2, MinusCircle, XCircle } from "lucide-react";
import { useState } from "react";
import { STATUS_LABEL, type RunStatus, type TestResult } from "../lib/logic";
import { Modal } from "./ui";

const TONE: Record<RunStatus, { cls: string; Icon: typeof CheckCircle2 }> = {
  passed: { cls: "bg-green-50 text-[#006c10] ring-green-200", Icon: CheckCircle2 },
  failed: { cls: "bg-red-50 text-red-700 ring-red-200", Icon: XCircle },
  error: { cls: "bg-amber-50 text-amber-800 ring-amber-200", Icon: AlertTriangle },
  skipped: { cls: "bg-zinc-100 text-zinc-600 ring-zinc-200", Icon: MinusCircle },
  queued: { cls: "bg-zinc-100 text-zinc-600 ring-zinc-200", Icon: CircleDashed },
  running: { cls: "bg-brand-50 text-brand-800 ring-brand-100", Icon: Loader2 },
};

// A result is always an icon and a word, never a color alone
export function ResultBadge({ status }: { status: RunStatus }) {
  const t = TONE[status];
  return <span className={clsx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1", t.cls)}>
    <t.Icon className={clsx("size-3.5", status === "running" && "animate-spin")} />{STATUS_LABEL[status]}</span>;
}

export const modeLabel = (m: TestResult["mode"]) => m === "full" ? "complet (staging)" : m === "read" ? "lecture seule" : "—";

export function TestResultCard({ r }: { r: TestResult }) {
  const [open, setOpen] = useState(r.status === "failed" || r.status === "error");
  const [evidence, setEvidence] = useState(false);
  const [shot, setShot] = useState<{ label: string; jpeg: string } | null>(null);
  return (
    <section className={clsx("rounded-xl bg-white ring-1 shadow-sm", r.status === "failed" ? "ring-red-200" : "ring-zinc-200/80")}>
      <button className="flex w-full items-start gap-3 px-5 py-4 text-left" onClick={() => setOpen(!open)} aria-expanded={open}>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2"><span className="font-medium text-zinc-900">{r.label}</span><ResultBadge status={r.status} />
            {r.mode && <span className="text-xs text-zinc-500">mode {modeLabel(r.mode)}</span>}</div>
          <p className="mt-1 text-sm text-zinc-600">{r.summary}</p>
          {r.goal && <p className="mt-0.5 text-xs text-zinc-500">{r.goal}</p>}
        </div>
        <ChevronDown className={clsx("mt-1 size-4 shrink-0 text-zinc-400 transition", open && "rotate-180")} />
      </button>
      {open && <div className="space-y-4 border-t border-zinc-100 px-5 py-4">
        {!!r.checks?.length && <ul className="space-y-1.5 text-sm">{r.checks.map((c, i) => (
          <li key={i} className="flex gap-2">
            {c.ok === null ? <Info className="mt-0.5 size-4 shrink-0 text-zinc-400" /> : c.ok ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-[#006c10]" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-red-600" />}
            <span><span className="font-medium">{c.label}</span>{c.detail && <span className="text-zinc-500"> · {c.detail}</span>}</span></li>))}</ul>}
        {!!r.shots?.length && <div>
          <h4 className="mb-2 text-xs font-medium uppercase tracking-wide text-zinc-500">Captures</h4>
          <div className="flex flex-wrap gap-3">{r.shots.map((s, i) => (
            <button key={i} onClick={() => setShot(s)} className="w-40 overflow-hidden rounded-lg ring-1 ring-zinc-200 hover:ring-brand-500">
              <img src={`data:image/jpeg;base64,${s.jpeg}`} alt={s.label} className="h-28 w-full object-cover object-top" />
              <span className="block truncate px-2 py-1 text-left text-xs text-zinc-600">{s.label}</span></button>))}</div></div>}
        {!!r.orders?.length && <p className="text-xs text-zinc-500">Commandes de test créées : {r.orders.join(", ")}</p>}
        {!!r.evidence?.length && <div>
          <button className="text-sm font-medium text-brand-700 underline" onClick={() => setEvidence(!evidence)}>
            {evidence ? "Masquer" : "Voir"} les {r.evidence.length} appels enregistrés</button>
          {evidence && <div className="mt-2 max-h-96 overflow-auto rounded-lg bg-zinc-950 p-3 font-mono text-[11px] leading-relaxed text-zinc-200">
            {r.evidence.map((e, i) => <div key={i} className="mb-2">
              <span className="text-zinc-400">[{e.client}] {e.action}</span> {e.method} {e.url} → <span className={e.status >= 400 || e.status === 0 ? "text-red-300" : "text-green-300"}>{e.status}</span> <span className="text-zinc-500">{e.ms} ms</span>
              {e.request != null && <div className="text-zinc-400">↑ {JSON.stringify(e.request).slice(0, 300)}</div>}
              <div className="text-zinc-400">↓ {e.response.slice(0, 300)}</div></div>)}</div>}
        </div>}
      </div>}
      <Modal xl open={!!shot} title={shot?.label ?? ""} onClose={() => setShot(null)}>
        {shot && <img src={`data:image/jpeg;base64,${shot.jpeg}`} alt={shot.label} className="mx-auto max-h-[75vh] rounded-lg ring-1 ring-zinc-200" />}
      </Modal>
    </section>
  );
}
