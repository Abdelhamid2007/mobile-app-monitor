import { Field, Input, Select } from "./ui";

export interface When { name: string; cadence: "daily" | "weekdays" | "weekly"; hour: number; minute: number; weekday: number }
export const BLANK_WHEN: When = { name: "", cadence: "daily", hour: 6, minute: 0, weekday: 0 };
export const WEEKDAYS = ["lundi", "mardi", "mercredi", "jeudi", "vendredi", "samedi", "dimanche"];
export const cadenceLabel = (w: Pick<When, "cadence" | "hour" | "minute" | "weekday">) => {
  const at = `${String(w.hour).padStart(2, "0")}:${String(w.minute).padStart(2, "0")}`;
  return w.cadence === "daily" ? `Tous les jours à ${at}` : w.cadence === "weekdays" ? `Du lundi au vendredi à ${at}` : `Chaque ${WEEKDAYS[w.weekday]} à ${at}`;
};

export function ScheduleFields({ value, onChange }: { value: When; onChange: (w: When) => void }) {
  const time = `${String(value.hour).padStart(2, "0")}:${String(value.minute).padStart(2, "0")}`;
  return (
    <div className="grid gap-4 sm:grid-cols-4">
      <div className="sm:col-span-2"><Field label="Nom de la programmation"><Input required minLength={2} value={value.name} placeholder="Tests de nuit Android" onChange={(e) => onChange({ ...value, name: e.target.value })} /></Field></div>
      <Field label="Fréquence"><Select value={value.cadence} onChange={(e) => onChange({ ...value, cadence: e.target.value as When["cadence"] })}>
        <option value="daily">Tous les jours</option><option value="weekdays">Du lundi au vendredi</option><option value="weekly">Chaque semaine</option></Select></Field>
      <Field label="Heure (Maroc)"><Input type="time" required value={time} onChange={(e) => { const [h, m] = e.target.value.split(":").map(Number); onChange({ ...value, hour: h || 0, minute: m || 0 }); }} /></Field>
      {value.cadence === "weekly" && <Field label="Jour"><Select value={value.weekday} onChange={(e) => onChange({ ...value, weekday: Number(e.target.value) })}>
        {WEEKDAYS.map((d, i) => <option key={d} value={i}>{d}</option>)}</Select></Field>}
    </div>
  );
}
