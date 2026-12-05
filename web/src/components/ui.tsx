import { clsx } from "clsx";
import { AlertTriangle, CheckCircle2, CircleDashed, PauseCircle, XCircle, Loader2, X } from "lucide-react";
import { useEffect, type ButtonHTMLAttributes, type InputHTMLAttributes, type ReactNode, type SelectHTMLAttributes } from "react";
import type { State } from "../lib/api";

export function Button({ variant = "primary", size = "md", loading, className, children, ...rest }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "secondary" | "ghost" | "danger"; size?: "sm" | "md"; loading?: boolean }) {
  return (
    <button {...rest} disabled={rest.disabled || loading}
      className={clsx("inline-flex items-center justify-center gap-2 rounded-lg font-medium transition focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-brand-500 disabled:opacity-50 disabled:cursor-not-allowed",
        size === "sm" ? "px-2.5 py-1.5 text-sm" : "px-4 py-2 text-sm",
        variant === "primary" && "bg-brand-900 text-white hover:bg-brand-800 shadow-sm",
        variant === "secondary" && "bg-white text-zinc-800 ring-1 ring-zinc-200 hover:bg-zinc-50 shadow-sm",
        variant === "ghost" && "text-zinc-600 hover:bg-zinc-100",
        variant === "danger" && "bg-white text-red-700 ring-1 ring-red-200 hover:bg-red-50",
        className)}>
      {loading && <Loader2 className="size-4 animate-spin" />}{children}
    </button>
  );
}

export function Card({ title, action, children, className, padded = true }: { title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; padded?: boolean }) {
  return (
    <section className={clsx("rounded-xl bg-white ring-1 ring-zinc-200/80 shadow-sm", className)}>
      {(title || action) && (
        <header className="flex items-center justify-between gap-3 border-b border-zinc-100 px-5 py-3.5">
          <h2 className="text-sm font-semibold text-zinc-900">{title}</h2>{action}
        </header>
      )}
      <div className={clsx(padded && "p-5")}>{children}</div>
    </section>
  );
}

export function Kpi({ label, value, hint, icon, tone }: { label: string; value: ReactNode; hint?: ReactNode; icon?: ReactNode; tone?: "good" | "critical" | "warning" }) {
  return (
    <div className="rounded-xl bg-white p-4 ring-1 ring-zinc-200/80 shadow-sm">
      <div className="flex items-center justify-between text-sm text-zinc-500">{label}<span className="text-zinc-400">{icon}</span></div>
      <div className={clsx("mt-2 text-2xl font-semibold num",
        tone === "good" && "text-[#006c10]", tone === "critical" && "text-red-700", tone === "warning" && "text-amber-700")}>{value}</div>
      {hint && <div className="mt-1 text-xs text-zinc-500">{hint}</div>}
    </div>
  );
}

const STATES: Record<State, { label: string; cls: string; Icon: typeof CheckCircle2 }> = {
  up: { label: "Opérationnel", cls: "bg-green-50 text-[#006c10] ring-green-200", Icon: CheckCircle2 },
  down: { label: "En panne", cls: "bg-red-50 text-red-700 ring-red-200", Icon: XCircle },
  degraded: { label: "Échec isolé", cls: "bg-amber-50 text-amber-800 ring-amber-200", Icon: AlertTriangle },
  paused: { label: "En pause", cls: "bg-zinc-100 text-zinc-600 ring-zinc-200", Icon: PauseCircle },
  unknown: { label: "Jamais vérifié", cls: "bg-zinc-100 text-zinc-600 ring-zinc-200", Icon: CircleDashed },
};

// A status is always an icon and a label, never a color alone
export function StatusBadge({ state }: { state: State }) {
  const s = STATES[state];
  return <span className={clsx("inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ring-1", s.cls)}><s.Icon className="size-3.5" />{s.label}</span>;
}

export function Field({ label, hint, children }: { label: string; hint?: ReactNode; children: ReactNode }) {
  return (
    <label className="block">
      <span className="text-sm font-medium text-zinc-800">{label}</span>
      <div className="mt-1.5">{children}</div>
      {hint && <span className="mt-1 block text-xs text-zinc-500">{hint}</span>}
    </label>
  );
}

const control = "w-full rounded-lg border-0 bg-white px-3 py-2 text-sm ring-1 ring-zinc-300 placeholder:text-zinc-400 focus:ring-2 focus:ring-brand-500 outline-none";
export const Input = (p: InputHTMLAttributes<HTMLInputElement>) => <input {...p} className={clsx(control, p.className)} />;
export const Select = (p: SelectHTMLAttributes<HTMLSelectElement>) => <select {...p} className={clsx(control, p.className)} />;
export const TextArea = (p: React.TextareaHTMLAttributes<HTMLTextAreaElement>) => <textarea {...p} className={clsx(control, "font-mono", p.className)} />;

export function Modal({ open, title, onClose, children, wide, xl }: { open: boolean; title: string; onClose: () => void; children: ReactNode; wide?: boolean; xl?: boolean }) {
  useEffect(() => {
    const esc = (e: KeyboardEvent) => e.key === "Escape" && onClose();
    if (open) window.addEventListener("keydown", esc);
    return () => window.removeEventListener("keydown", esc);
  }, [open, onClose]);
  if (!open) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-zinc-900/40 p-4 pt-[6vh] backdrop-blur-sm" onMouseDown={onClose}>
      <div role="dialog" aria-modal="true" aria-label={title} onMouseDown={(e) => e.stopPropagation()}
        className={clsx("w-full rounded-2xl bg-white shadow-xl ring-1 ring-zinc-200", xl ? "max-w-5xl" : wide ? "max-w-2xl" : "max-w-md")}>
        <div className="flex items-center justify-between border-b border-zinc-100 px-5 py-4">
          <h2 className="font-semibold">{title}</h2>
          <button onClick={onClose} className="rounded-md p-1 text-zinc-500 hover:bg-zinc-100" aria-label="Fermer"><X className="size-4" /></button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

export function Empty({ icon, title, children }: { icon: ReactNode; title: string; children?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center rounded-xl border border-dashed border-zinc-300 bg-white px-6 py-14 text-center">
      <div className="mb-3 rounded-full bg-brand-50 p-3 text-brand-700">{icon}</div>
      <h3 className="font-semibold">{title}</h3>
      <div className="mt-1 max-w-md text-sm text-zinc-500">{children}</div>
    </div>
  );
}

export function ErrorBox({ error }: { error: unknown }) {
  if (!error) return null;
  return <div role="alert" className="rounded-lg bg-red-50 px-3 py-2 text-sm text-red-800 ring-1 ring-red-200">{error instanceof Error ? error.message : String(error)}</div>;
}

export function Spinner() {
  return <div className="flex items-center justify-center py-20 text-zinc-400"><Loader2 className="size-6 animate-spin" /></div>;
}

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div><h1 className="text-2xl font-semibold tracking-tight">{title}</h1>{subtitle && <p className="mt-1 text-sm text-zinc-500">{subtitle}</p>}</div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </div>
  );
}

export function Segmented<T extends string | number>({ value, options, onChange }: { value: T; options: { value: T; label: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="inline-flex rounded-lg bg-zinc-100 p-0.5" role="radiogroup">
      {options.map((o) => (
        <button key={String(o.value)} role="radio" aria-checked={o.value === value} onClick={() => onChange(o.value)}
          className={clsx("rounded-md px-3 py-1 text-sm font-medium transition", o.value === value ? "bg-white shadow-sm text-zinc-900" : "text-zinc-500 hover:text-zinc-800")}>{o.label}</button>
      ))}
    </div>
  );
}
