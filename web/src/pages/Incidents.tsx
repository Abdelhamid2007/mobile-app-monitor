import { useQuery } from "@tanstack/react-query";
import { CheckCircle2, Siren } from "lucide-react";
import { useState } from "react";
import { Link } from "react-router-dom";
import { Card, Empty, ErrorBox, PageHeader, Segmented, Spinner } from "../components/ui";
import { scoped, type Incident } from "../lib/api";
import { dateTime, duration } from "../lib/format";

export default function Incidents() {
  const [days, setDays] = useState(30);
  const { data, isLoading, error } = useQuery({ queryKey: ["incidents", days], queryFn: () => scoped<{ incidents: Incident[] }>(`/api/incidents?days=${days}`), refetchInterval: 30_000 });
  const list = data?.incidents ?? [];
  const total = list.reduce((s, i) => s + ((i.ended ?? Date.now() / 1000) - i.started), 0);
  return (
    <>
      <PageHeader title="Incidents" subtitle={data && `${list.length} incident(s), ${duration(total)} de panne cumulée`}
        actions={<Segmented value={days} onChange={setDays} options={[{ value: 7, label: "7 j" }, { value: 30, label: "30 j" }, { value: 90, label: "90 j" }, { value: 365, label: "1 an" }]} />} />
      {isLoading ? <Spinner /> : error ? <ErrorBox error={error} /> : !list.length ? (
        <Empty icon={<CheckCircle2 className="size-6" />} title="Aucun incident sur la période">Chaque panne confirmée (plusieurs échecs de suite) apparaîtra ici avec sa durée et sa cause.</Empty>
      ) : (
        <Card padded={false}><div className="overflow-x-auto"><table className="w-full text-sm">
          <thead className="border-b border-zinc-100 text-left text-xs text-zinc-500"><tr>
            <th className="px-5 py-3 font-medium">Service</th><th className="px-3 py-3 font-medium">Début</th><th className="px-3 py-3 font-medium">Fin</th>
            <th className="px-3 py-3 text-right font-medium">Durée</th><th className="px-5 py-3 font-medium">Cause</th></tr></thead>
          <tbody className="divide-y divide-zinc-100">{list.map((i) => (
            <tr key={i.id} className={i.ended ? "" : "bg-red-50/50"}>
              <td className="px-5 py-3"><Link to={`/app/monitors/${i.monitor_id}`} className="font-medium hover:underline">{i.monitor_name}</Link></td>
              <td className="px-3 py-3 num">{dateTime(i.started)}</td>
              <td className="px-3 py-3 num">{i.ended ? dateTime(i.ended) : <span className="inline-flex items-center gap-1 font-medium text-red-700"><Siren className="size-3.5" />en cours</span>}</td>
              <td className="px-3 py-3 text-right num">{duration((i.ended ?? Date.now() / 1000) - i.started)}</td>
              <td className="px-5 py-3 text-zinc-600">{i.cause}</td></tr>))}</tbody>
        </table></div></Card>
      )}
    </>
  );
}
