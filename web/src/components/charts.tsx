import { useState } from "react";
import { Area, Bar, BarChart, CartesianGrid, Line, LineChart, ResponsiveContainer, Scatter, ComposedChart, Tooltip, XAxis, YAxis } from "recharts";
import type { Series, Step } from "../lib/api";
import { day, ms, pct, shortTime } from "../lib/format";

const SERIES = "#257de0", GOOD = "#0aac23", WARN = "#fbb315", CRIT = "#dc3c3d", GRID = "#e7e7e7", AXIS = "#c2c2c2";
const tick = { fontSize: 11, fill: "#666666" };

function Tip({ children }: { children: React.ReactNode }) {
  return <div className="rounded-lg bg-zinc-900 px-3 py-2 text-xs text-white shadow-lg">{children}</div>;
}

// Response time over the period: one line, failures as red marks on the baseline
export function ResponseChart({ points, hours }: { points: Series["points"]; hours: number }) {
  const data = points.map((p) => ({ ...p, fail: p.failed ? 0 : null }));
  if (!data.length) return <div className="flex h-64 items-center justify-center text-sm text-zinc-400">Pas encore de vérification sur cette période.</div>;
  return (
    <div className="h-64" role="img" aria-label="Temps de réponse sur la période">
      <ResponsiveContainer width="100%" height="100%">
        <ComposedChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <defs>
            <linearGradient id="rt" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0%" stopColor={SERIES} stopOpacity={0.18} /><stop offset="100%" stopColor={SERIES} stopOpacity={0} />
            </linearGradient>
          </defs>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="ts" type="number" domain={["dataMin", "dataMax"]} tick={tick} stroke={AXIS} tickLine={false}
            tickFormatter={(t) => shortTime(t, hours > 24)} minTickGap={40} />
          <YAxis tick={tick} stroke={AXIS} tickLine={false} axisLine={false} width={68} tickFormatter={(v) => ms(v)} />
          <Tooltip cursor={{ stroke: AXIS }} content={({ active, payload }) => {
            if (!active || !payload?.length) return null;
            const p = payload[0].payload as Series["points"][number];
            return <Tip><div className="font-medium">{shortTime(p.ts, true)}</div>
              <div>Temps moyen : {ms(p.ms)}</div>
              {p.failed > 0 && <div className="text-red-300">{p.failed} échec(s) sur {p.n}</div>}
              {p.n > 1 && <div className="text-zinc-400">{p.n} vérifications regroupées</div>}</Tip>;
          }} />
          <Area type="monotone" dataKey="ms" stroke={SERIES} strokeWidth={2} fill="url(#rt)" connectNulls isAnimationActive={false} dot={false} activeDot={{ r: 4 }} />
          <Scatter dataKey="fail" fill={CRIT} shape="circle" isAnimationActive={false} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}

// One bar per day over 90 days, colored by the status steps, with a hover label
export function UptimeBars({ days }: { days: Series["days"] }) {
  const [hover, setHover] = useState<number | null>(null);
  const color = (u: number | null, n: number) => !n ? "#e4e4e7" : (u ?? 0) >= 99.5 ? GOOD : (u ?? 0) >= 95 ? WARN : CRIT;
  const h = hover !== null ? days[hover] : null;
  return (
    <div>
      <div className="flex h-10 items-end gap-[2px]" onMouseLeave={() => setHover(null)}>
        {days.map((d, i) => (
          <div key={d.day} onMouseEnter={() => setHover(i)} title={`${day(d.day)} : ${d.checks ? pct(d.uptime) : "pas de données"}`}
            className="h-full flex-1 rounded-[2px] transition-opacity hover:opacity-70" style={{ background: color(d.uptime, d.checks) }} />
        ))}
      </div>
      <div className="mt-2 flex justify-between text-xs text-zinc-500">
        <span>il y a 90 jours</span>
        <span className="num">{h ? `${day(h.day)} : ${h.checks ? pct(h.uptime) + ` (${h.checks} vérif.)` : "pas de données"}` : "Survole une barre"}</span>
        <span>aujourd'hui</span>
      </div>
    </div>
  );
}

export function Sparkline({ points }: { points: Series["points"] }) {
  if (points.length < 2) return <div className="h-10" />;
  return (
    <div className="h-10" aria-hidden>
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={points}><Line type="monotone" dataKey="ms" stroke={SERIES} strokeWidth={1.5} dot={false} isAnimationActive={false} connectNulls />
          <YAxis hide domain={["dataMin", "dataMax"]} /></LineChart>
      </ResponsiveContainer>
    </div>
  );
}

// Time of each step of the last journey run
export function StepsChart({ steps }: { steps: Step[] }) {
  const max = Math.max(...steps.map((s) => s.ms), 1);
  return (
    <ol className="space-y-2">
      {steps.map((s, i) => (
        <li key={i} className="grid grid-cols-[minmax(0,14rem)_1fr_4.5rem] items-center gap-3 text-sm">
          <span className="truncate" title={s.name}>{i + 1}. {s.name}</span>
          <div className="h-2.5 rounded-full bg-zinc-100">
            <div className="h-2.5 rounded-full" style={{ width: `${Math.max(2, (100 * s.ms) / max)}%`, background: s.ok ? SERIES : CRIT }} />
          </div>
          <span className={`num text-right ${s.ok ? "text-zinc-600" : "font-medium text-red-700"}`}>{s.ok ? ms(s.ms) : "échec"}</span>
        </li>
      ))}
    </ol>
  );
}

// Checks per hour over 24 h across the platform: passed and failed stacked (they sum to the total)
export function HourlyChecks({ hourly }: { hourly: { hour: number; checks: number; failed: number }[] }) {
  const data = hourly.map((h) => ({ hour: h.hour, ok: h.checks - (h.failed || 0), failed: h.failed || 0 }));
  if (!data.length) return <div className="flex h-56 items-center justify-center text-sm text-zinc-400">Aucune vérification ces 24 dernières heures.</div>;
  return (
    <div>
      <div className="mb-2 flex gap-4 text-xs text-zinc-600">
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: SERIES }} />Réussies</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: CRIT }} />Échouées</span>
      </div>
      <div className="h-56">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }} barCategoryGap={2}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="hour" tick={tick} stroke={AXIS} tickLine={false} tickFormatter={(t) => shortTime(t)} minTickGap={30} />
            <YAxis tick={tick} stroke={AXIS} tickLine={false} axisLine={false} width={40} allowDecimals={false} />
            <Tooltip cursor={{ fill: "#f4f4f5" }} content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload as { hour: number; ok: number; failed: number };
              return <Tip><div className="font-medium">{shortTime(p.hour, true)}</div><div>{p.ok} réussies</div><div>{p.failed} échouées</div></Tip>;
            }} />
            <Bar dataKey="ok" stackId="a" fill={SERIES} isAnimationActive={false} />
            <Bar dataKey="failed" stackId="a" fill={CRIT} radius={[4, 4, 0, 0]} isAnimationActive={false} />
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

