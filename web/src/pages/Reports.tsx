import { useMutation } from "@tanstack/react-query";
import { Download, FileText, Printer } from "lucide-react";
import { useRef, useState } from "react";
import { Button, Card, ErrorBox, Field, Input, PageHeader } from "../components/ui";
import { scoped } from "../lib/api";

function lastMonth() {
  const d = new Date(); d.setDate(1); d.setMonth(d.getMonth() - 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
}

export default function Reports() {
  const [month, setMonth] = useState(lastMonth());
  const [sla, setSla] = useState(99.5);
  const frame = useRef<HTMLIFrameElement>(null);
  const make = useMutation({ mutationFn: () => scoped<{ html: string; month: string }>(`/api/report?month=${month}&sla=${sla}`) });
  const download = () => {
    if (!make.data) return;
    const url = URL.createObjectURL(new Blob([make.data.html], { type: "text/html" }));
    const a = document.createElement("a"); a.href = url; a.download = `rapport-${make.data.month}.html`; a.click(); URL.revokeObjectURL(url);
  };
  return (
    <>
      <PageHeader title="Rapports mensuels" subtitle="Disponibilité, pannes et temps de réponse de chaque service, prêts à envoyer en PDF." />
      <Card>
        <form className="flex flex-wrap items-end gap-4" onSubmit={(e) => { e.preventDefault(); make.mutate(); }}>
          <Field label="Mois"><Input type="month" value={month} onChange={(e) => setMonth(e.target.value)} required /></Field>
          <Field label="Objectif de disponibilité (%)"><Input type="number" step="0.1" min={50} max={100} value={sla} onChange={(e) => setSla(Number(e.target.value))} /></Field>
          <Button type="submit" loading={make.isPending}><FileText className="size-4" />Générer</Button>
          {make.data && <>
            <Button type="button" variant="secondary" onClick={() => frame.current?.contentWindow?.print()}><Printer className="size-4" />Imprimer / PDF</Button>
            <Button type="button" variant="secondary" onClick={download}><Download className="size-4" />Télécharger</Button></>}
        </form>
        <div className="mt-4"><ErrorBox error={make.error} /></div>
      </Card>
      {make.data && <Card className="mt-4" padded={false}>
        <iframe ref={frame} title="Rapport" sandbox="allow-modals allow-same-origin" srcDoc={make.data.html} className="h-[70vh] w-full rounded-xl" />
      </Card>}
    </>
  );
}
