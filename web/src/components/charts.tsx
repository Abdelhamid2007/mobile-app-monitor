import { useState } from "react";
import { Area, Bar, BarChart, CartesianGrid, Cell, Line, LineChart, ResponsiveContainer, Scatter, ComposedChart, Tooltip, XAxis, YAxis } from "recharts";
import type { OrgStats, RunSummary, Series, Severity, Step } from "../lib/api";
import { dateTime, day, duration, ms, pct, shortTime } from "../lib/format";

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


const SERIES_2 = "#f47230", SERIOUS = "#f18a59", MUTED = "#a1a1aa";
type Daily = OrgStats["daily"];

function Legend({ items }: { items: { label: string; color: string }[] }) {
  return <div className="mb-2 flex flex-wrap gap-4 text-xs text-zinc-600">{items.map((i) =>
    <span key={i.label} className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: i.color }} />{i.label}</span>)}</div>;
}
const empty = (h = "h-56") => <div className={`flex ${h} items-center justify-center text-sm text-zinc-400`}>Pas de données sur cette période.</div>;

// Availability day by day; the bar takes the status step of its value, the label says it
export function DailyUptime({ daily }: { daily: Daily }) {
  const data = daily.filter((d) => d.checks);
  if (!data.length) return empty();
  const low = Math.min(...data.map((d) => d.uptime ?? 100));
  const floor = low >= 99 ? 98 : low >= 95 ? 90 : Math.max(0, Math.floor(low / 10) * 10 - 10);
  return (
    <div className="h-56" role="img" aria-label="Disponibilité par jour">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={daily} margin={{ top: 4, right: 4, bottom: 0, left: 0 }} barCategoryGap={2}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="day" tick={tick} stroke={AXIS} tickLine={false} tickFormatter={day} minTickGap={24} />
          <YAxis tick={tick} stroke={AXIS} tickLine={false} axisLine={false} width={52} domain={[floor, 100]} allowDataOverflow tickFormatter={(v) => `${v} %`} />
          <Tooltip cursor={{ fill: "#f4f4f5" }} content={({ active, payload }) => {
            if (!active || !payload?.length) return null;
            const d = payload[0].payload as Daily[number];
            return <Tip><div className="font-medium">{day(d.day)}</div><div>Disponibilité : {d.checks ? pct(d.uptime) : "pas de données"}</div>
              <div>{d.failed} échec(s) sur {d.checks}</div>{d.downtime_s > 0 && <div>Panne : {duration(d.downtime_s)}</div>}</Tip>;
          }} />
          <Bar dataKey="uptime" radius={[4, 4, 0, 0]} isAnimationActive={false}>
            {daily.map((d) => <Cell key={d.day} fill={!d.checks ? "#e4e4e7" : (d.uptime ?? 0) >= 99.5 ? GOOD : (d.uptime ?? 0) >= 95 ? WARN : CRIT} />)}
          </Bar>
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

// Average and p95 response time per day: two measures of the same unit on one axis
export function DailyTimes({ daily }: { daily: Daily }) {
  if (!daily.some((d) => d.avg_ms !== null)) return empty();
  return (
    <div>
      <Legend items={[{ label: "Temps moyen", color: SERIES }, { label: "p95 (95 % des réponses plus rapides)", color: SERIES_2 }]} />
      <div className="h-56" role="img" aria-label="Temps de réponse par jour">
        <ResponsiveContainer width="100%" height="100%">
          <LineChart data={daily} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="day" tick={tick} stroke={AXIS} tickLine={false} tickFormatter={day} minTickGap={24} />
            <YAxis tick={tick} stroke={AXIS} tickLine={false} axisLine={false} width={68} tickFormatter={(v) => ms(v)} />
            <Tooltip cursor={{ stroke: AXIS }} content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const d = payload[0].payload as Daily[number];
              return <Tip><div className="font-medium">{day(d.day)}</div><div>Moyen : {ms(d.avg_ms)}</div><div>p95 : {ms(d.p95_ms)}</div></Tip>;
            }} />
            <Line type="monotone" dataKey="avg_ms" stroke={SERIES} strokeWidth={2} dot={false} activeDot={{ r: 4 }} connectNulls isAnimationActive={false} />
            <Line type="monotone" dataKey="p95_ms" stroke={SERIES_2} strokeWidth={2} dot={false} activeDot={{ r: 4 }} connectNulls isAnimationActive={false} />
          </LineChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}

// Incidents started each day
export function DailyIncidents({ daily }: { daily: Daily }) {
  if (!daily.some((d) => d.checks)) return empty();
  return (
    <div className="h-56" role="img" aria-label="Incidents par jour">
      <ResponsiveContainer width="100%" height="100%">
        <BarChart data={daily} margin={{ top: 4, right: 4, bottom: 0, left: 0 }} barCategoryGap={2}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="day" tick={tick} stroke={AXIS} tickLine={false} tickFormatter={day} minTickGap={24} />
          <YAxis tick={tick} stroke={AXIS} tickLine={false} axisLine={false} width={32} allowDecimals={false} />
          <Tooltip cursor={{ fill: "#f4f4f5" }} content={({ active, payload }) => {
            if (!active || !payload?.length) return null;
            const d = payload[0].payload as Daily[number];
            return <Tip><div className="font-medium">{day(d.day)}</div><div>{d.incidents} incident(s)</div><div>Panne cumulée : {d.downtime_s ? duration(d.downtime_s) : "aucune"}</div></Tip>;
          }} />
          <Bar dataKey="incidents" fill={SERIES} radius={[4, 4, 0, 0]} isAnimationActive={false} />
        </BarChart>
      </ResponsiveContainer>
    </div>
  );
}

export const SEVERITY: Record<Severity, { label: string; color: string }> = {
  blocker: { label: "Bloquant", color: CRIT }, major: { label: "Majeur", color: SERIOUS },
  minor: { label: "Mineur", color: WARN }, cosmetic: { label: "Cosmétique", color: MUTED },
};

// AI test campaigns over time: average persona score, and issues by severity
export function ScoreTrend({ runs }: { runs: RunSummary[] }) {
  const data = runs.filter((r) => r.score !== null);
  if (!data.length) return empty();
  return (
    <div className="h-56" role="img" aria-label="Note moyenne des personas par campagne">
      <ResponsiveContainer width="100%" height="100%">
        <LineChart data={data} margin={{ top: 8, right: 8, bottom: 0, left: 0 }}>
          <CartesianGrid stroke={GRID} vertical={false} />
          <XAxis dataKey="created" tick={tick} stroke={AXIS} tickLine={false} tickFormatter={(t) => day(t)} minTickGap={24} />
          <YAxis tick={tick} stroke={AXIS} tickLine={false} axisLine={false} width={32} domain={[0, 10]} />
          <Tooltip cursor={{ stroke: AXIS }} content={({ active, payload }) => {
            if (!active || !payload?.length) return null;
            const r = payload[0].payload as RunSummary;
            return <Tip><div className="font-medium">{dateTime(r.created)}</div><div>Note moyenne : {r.score?.toLocaleString("fr-FR")} / 10</div><div>{r.personas} persona(s){r.org ? ` · ${r.org}` : ""}</div></Tip>;
          }} />
          <Line type="monotone" dataKey="score" stroke={SERIES} strokeWidth={2} dot={{ r: 4, strokeWidth: 2, stroke: "#fff", fill: SERIES }} isAnimationActive={false} />
        </LineChart>
      </ResponsiveContainer>
    </div>
  );
}

export function IssuesBySeverity({ runs }: { runs: RunSummary[] }) {
  if (!runs.length) return empty();
  const keys = Object.keys(SEVERITY) as Severity[];
  const data = runs.map((r) => ({ created: r.created, run_id: r.run_id, ...r.issues }));
  return (
    <div>
      <Legend items={keys.map((k) => SEVERITY[k])} />
      <div className="h-56" role="img" aria-label="Problèmes trouvés par gravité et par campagne">
        <ResponsiveContainer width="100%" height="100%">
          <BarChart data={data} margin={{ top: 4, right: 4, bottom: 0, left: 0 }} barCategoryGap="20%" maxBarSize={48}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="created" tick={tick} stroke={AXIS} tickLine={false} tickFormatter={(t) => day(t)} minTickGap={24} />
            <YAxis tick={tick} stroke={AXIS} tickLine={false} axisLine={false} width={32} allowDecimals={false} />
            <Tooltip cursor={{ fill: "#f4f4f5" }} content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const r = payload[0].payload as Record<Severity, number> & { created: number };
              return <Tip><div className="font-medium">{dateTime(r.created)}</div>{keys.map((k) => <div key={k}>{SEVERITY[k].label} : {r[k]}</div>)}</Tip>;
            }} />
            {keys.map((k, i) => <Bar key={k} dataKey={k} stackId="s" fill={SEVERITY[k].color} stroke="#fff" strokeWidth={1}
              radius={i === keys.length - 1 ? [4, 4, 0, 0] : undefined} isAnimationActive={false} />)}
          </BarChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
