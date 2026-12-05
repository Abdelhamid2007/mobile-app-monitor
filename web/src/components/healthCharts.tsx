import { Area, AreaChart, CartesianGrid, ResponsiveContainer, Tooltip, XAxis, YAxis } from "recharts";
import type { HealthPoint } from "../lib/dataHealth";
import { shortTime } from "../lib/format";

const ACCEPTED = "#257de0", DROPPED = "#dc3c3d", GRID = "#e7e7e7", AXIS = "#c2c2c2";
const tick = { fontSize: 11, fill: "#666666" };
const n = (v: number) => v.toLocaleString("fr-FR");

// Accepted and dropped events per bucket, stacked: the top of the stack is everything received
export function AcceptedDroppedChart({ points, long }: { points: HealthPoint[]; long: boolean }) {
  if (!points.some((p) => p.accepted || p.dropped))
    return <div className="flex h-64 items-center justify-center text-sm text-zinc-400">Aucun événement reçu sur cette période.</div>;
  return (
    <div>
      <div className="mb-2 flex gap-4 text-xs text-zinc-600">
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: ACCEPTED }} />Acceptés</span>
        <span className="flex items-center gap-1.5"><span className="size-2.5 rounded-sm" style={{ background: DROPPED }} />Rejetés</span>
      </div>
      <div className="h-64" role="img" aria-label="Événements acceptés et rejetés sur la période">
        <ResponsiveContainer width="100%" height="100%">
          <AreaChart data={points} margin={{ top: 4, right: 8, bottom: 0, left: 0 }}>
            <CartesianGrid stroke={GRID} vertical={false} />
            <XAxis dataKey="ts" type="number" domain={["dataMin", "dataMax"]} tick={tick} stroke={AXIS} tickLine={false}
              tickFormatter={(t) => shortTime(t, long)} minTickGap={40} />
            <YAxis tick={tick} stroke={AXIS} tickLine={false} axisLine={false} width={48} allowDecimals={false} tickFormatter={n} />
            <Tooltip cursor={{ stroke: AXIS }} content={({ active, payload }) => {
              if (!active || !payload?.length) return null;
              const p = payload[0].payload as HealthPoint;
              return <div className="rounded-lg bg-zinc-900 px-3 py-2 text-xs text-white shadow-lg">
                <div className="font-medium">{shortTime(p.ts, true)}</div><div>{n(p.accepted)} acceptés</div>
                <div className={p.dropped ? "text-red-300" : ""}>{n(p.dropped)} rejetés</div></div>;
            }} />
            <Area type="monotone" dataKey="accepted" stackId="e" stroke={ACCEPTED} fill={ACCEPTED} fillOpacity={0.2} strokeWidth={2} isAnimationActive={false} />
            <Area type="monotone" dataKey="dropped" stackId="e" stroke={DROPPED} fill={DROPPED} fillOpacity={0.35} strokeWidth={2} isAnimationActive={false} />
          </AreaChart>
        </ResponsiveContainer>
      </div>
    </div>
  );
}
