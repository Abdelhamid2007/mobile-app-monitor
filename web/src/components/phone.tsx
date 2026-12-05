import { clsx } from "clsx";
import { CheckCircle2, ChevronLeft, ChevronRight, Pause, Play, XCircle } from "lucide-react";
import { useEffect, useState, type ReactNode } from "react";
import type { PlayResult } from "../lib/api";
import { ms } from "../lib/format";

// A device drawn around a screen: phone, tablet or browser window, at the viewport's proportions
export function DeviceFrame({ kind = "phone", width, height, children, label, maxHeight = 640 }:
  { kind?: "phone" | "tablet" | "desktop"; width: number; height: number; children: ReactNode; label?: string; maxHeight?: number }) {
  const scale = Math.min(1, maxHeight / height, (kind === "desktop" ? 720 : 420) / width);
  const w = Math.round(width * scale), h = Math.round(height * scale);
  if (kind === "desktop") {
    return (
      <figure className="inline-block">
        <div className="overflow-hidden rounded-lg bg-zinc-800 shadow-xl ring-1 ring-black/10" style={{ width: w }}>
          <div className="flex items-center gap-1.5 px-3 py-2"><span className="size-2.5 rounded-full bg-zinc-600" /><span className="size-2.5 rounded-full bg-zinc-600" /><span className="size-2.5 rounded-full bg-zinc-600" /></div>
          <div className="bg-white" style={{ width: w, height: h }}>{children}</div>
        </div>
        {label && <figcaption className="mt-2 text-center text-xs text-zinc-500">{label}</figcaption>}
      </figure>
    );
  }
  const bezel = kind === "tablet" ? 14 : 10;
  return (
    <figure className="inline-block">
      <div className={clsx("relative bg-zinc-900 shadow-xl ring-1 ring-black/20", kind === "tablet" ? "rounded-[1.6rem]" : "rounded-[2.4rem]")}
        style={{ padding: bezel, width: w + 2 * bezel }}>
        {kind === "phone" && <div className="absolute left-1/2 top-[3px] h-1 w-14 -translate-x-1/2 rounded-full bg-zinc-700" />}
        <div className={clsx("overflow-hidden bg-white", kind === "tablet" ? "rounded-[0.9rem]" : "rounded-[1.8rem]")} style={{ width: w, height: h }}>{children}</div>
      </div>
      {label && <figcaption className="mt-2 text-center text-xs text-zinc-500">{label}</figcaption>}
    </figure>
  );
}

export const deviceKind = (name?: string | null): "phone" | "tablet" | "desktop" =>
  !name || /desktop/i.test(name) ? "desktop" : /ipad|tab/i.test(name) ? "tablet" : "phone";

// A scenario played step by step: the screen after each step, in its device
export function ScenarioPlayer({ result }: { result: PlayResult }) {
  const shots = result.steps.map((s, i) => s.shot ?? result.shots?.[i] ?? null);
  const last = result.steps.length - 1;
  const [i, setI] = useState(Math.max(0, result.ok ? 0 : last));
  const [playing, setPlaying] = useState(false);
  useEffect(() => { setI(Math.max(0, result.ok ? 0 : result.steps.length - 1)); setPlaying(false); }, [result]);
  useEffect(() => {
    if (!playing) return;
    const t = setTimeout(() => (i < last ? setI(i + 1) : setPlaying(false)), 1200);
    return () => clearTimeout(t);
  }, [playing, i, last]);
  const vp = result.viewport ?? { width: 390, height: 844 };
  const step = result.steps[i];
  return (
    <div className="grid gap-6 lg:grid-cols-[auto_1fr]">
      <div className="flex flex-col items-center gap-3">
        <DeviceFrame kind={deviceKind(result.device)} width={vp.width} height={vp.height} label={`${result.device ?? "Navigateur"} · ${vp.width}×${vp.height}`} maxHeight={560}>
          {shots[i] ? <img src={`data:image/jpeg;base64,${shots[i]}`} alt={`Écran après « ${step?.name} »`} className="size-full object-cover object-top" />
            : <div className="grid size-full place-items-center p-6 text-center text-sm text-zinc-400">Pas de capture pour cette étape</div>}
        </DeviceFrame>
        <div className="flex items-center gap-2">
          <button className="rounded-md p-1.5 text-zinc-600 ring-1 ring-zinc-200 hover:bg-zinc-50 disabled:opacity-40" disabled={i === 0} onClick={() => setI(i - 1)} aria-label="Étape précédente"><ChevronLeft className="size-4" /></button>
          <button className="rounded-md p-1.5 text-zinc-600 ring-1 ring-zinc-200 hover:bg-zinc-50" onClick={() => { if (i === last) setI(0); setPlaying(!playing); }} aria-label={playing ? "Pause" : "Lecture"}>{playing ? <Pause className="size-4" /> : <Play className="size-4" />}</button>
          <span className="w-16 text-center text-sm tabular-nums text-zinc-600">{i + 1} / {result.steps.length}</span>
          <button className="rounded-md p-1.5 text-zinc-600 ring-1 ring-zinc-200 hover:bg-zinc-50 disabled:opacity-40" disabled={i === last} onClick={() => setI(i + 1)} aria-label="Étape suivante"><ChevronRight className="size-4" /></button>
        </div>
      </div>
      <div className="min-w-0">
        <div className={clsx("mb-3 rounded-lg px-3 py-2 text-sm ring-1", result.ok ? "bg-green-50 text-[#006c10] ring-green-200" : "bg-red-50 text-red-800 ring-red-200")}>
          {result.ok ? `Scénario réussi en ${ms(result.ms)}.` : result.error}
        </div>
        <ol className="space-y-1">{result.steps.map((s, k) => (
          <li key={k}><button onClick={() => { setI(k); setPlaying(false); }} className={clsx("flex w-full items-start gap-3 rounded-lg px-3 py-2 text-left text-sm transition", k === i ? "bg-brand-50 ring-1 ring-brand-500" : "hover:bg-zinc-50")}>
            {s.ok ? <CheckCircle2 className="mt-0.5 size-4 shrink-0 text-[#0aac23]" aria-label="réussie" /> : <XCircle className="mt-0.5 size-4 shrink-0 text-[#dc3c3d]" aria-label="échouée" />}
            <span className="min-w-0 flex-1"><span className="block text-zinc-900">{k + 1}. {s.name}</span>
              {s.value && <span className="mt-0.5 block truncate font-mono text-xs text-zinc-500">→ {s.value}</span>}</span>
            <span className="tabular-nums text-zinc-500">{ms(s.ms)}</span></button></li>))}</ol>
      </div>
    </div>
  );
}
