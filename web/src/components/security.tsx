import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { BadgeCheck, CircleAlert, Download, FileKey2, KeyRound, Pencil, Plus, ShieldCheck, ShieldOff, Trash2 } from "lucide-react";
import { useState } from "react";
import { api, type CertList, type ClientCert, type Member, type NewCert, type Passkey } from "../lib/api";
import { ago, dateTime } from "../lib/format";
import { createPasskey, passkeysSupported, type CreateOptions } from "../lib/passkeys";
import { useSession } from "../lib/session";
import { Button, Card, ErrorBox, Field, Input, Modal, Segmented, Select, Spinner, TextArea } from "./ui";

// Status pills: always an icon and a word, never colour alone.
export function Pill({ tone, icon, children }: { tone: "good" | "neutral" | "warning"; icon: React.ReactNode; children: React.ReactNode }) {
  const cls = tone === "good" ? "bg-[#0aac23]/10 text-[#006c10]" : tone === "warning" ? "bg-[#fbb315]/15 text-[#7a5200]" : "bg-zinc-100 text-zinc-600";
  return <span className={`inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium ${cls}`}>{icon}{children}</span>;
}

export function SignInBadges({ u }: { u: Pick<Member, "passkeys" | "password_login" | "certs"> }) {
  return (
    <span className="flex flex-wrap gap-1">
      {u.passkeys ? <Pill tone="good" icon={<KeyRound className="size-3" />}>{u.passkeys} clé{u.passkeys > 1 ? "s" : ""}</Pill>
        : <Pill tone="neutral" icon={<KeyRound className="size-3" />}>Sans clé</Pill>}
      {u.password_login === 0 && <Pill tone="good" icon={<ShieldCheck className="size-3" />}>Sans mot de passe</Pill>}
      {u.certs !== undefined && (u.certs ? <Pill tone="good" icon={<FileKey2 className="size-3" />}>Certificat</Pill>
        : <Pill tone="warning" icon={<CircleAlert className="size-3" />}>Sans certificat</Pill>)}
    </span>
  );
}

const ALGS: Record<number, string> = { [-7]: "ECDSA P-256", [-8]: "Ed25519", [-257]: "RSA" };

export function PasskeysCard() {
  const { me, refresh } = useSession();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["passkeys"], queryFn: () => api<{ passkeys: Passkey[]; password_login: boolean; rp_id: string }>("/api/passkeys") });
  const done = () => { qc.invalidateQueries({ queryKey: ["passkeys"] }); refresh(); };
  const [name, setName] = useState<string | null>(null);
  const [renaming, setRenaming] = useState<Passkey | null>(null);
  const add = useMutation({
    mutationFn: async () => {
      const options = await api<CreateOptions>("/api/passkeys/options", { method: "POST" });
      const credential = await createPasskey(options);
      return api("/api/passkeys", { method: "POST", body: { name: name || "Clé d'accès", credential } });
    },
    onSuccess: () => { setName(null); done(); },
  });
  const rename = useMutation({ mutationFn: (p: Passkey) => api(`/api/passkeys/${p.id}`, { method: "PUT", body: { name: p.name } }), onSuccess: () => { setRenaming(null); done(); } });
  const remove = useMutation({ mutationFn: (id: number) => api(`/api/passkeys/${id}`, { method: "DELETE" }), onSuccess: done });
  const toggle = useMutation({ mutationFn: (allow: boolean) => api("/api/me/security", { method: "PUT", body: { password_login: allow } }), onSuccess: done });
  const keys = q.data?.passkeys ?? [];
  const passwordOn = q.data?.password_login ?? me?.password_login ?? true;
  return (
    <Card title="Clés d'accès" action={passkeysSupported() && <Button size="sm" onClick={() => { add.reset(); setName(defaultName()); }}><Plus className="size-4" />Ajouter</Button>}>
      <p className="text-sm text-zinc-600">Une clé d'accès remplace le mot de passe : ton téléphone ou ton ordinateur garde une clé privée et la débloque avec ton empreinte, ton visage ou ton code. Rien de secret ne quitte l'appareil, et elle ne fonctionne que sur ce site, ce qui la rend insensible au hameçonnage.</p>
      {!passkeysSupported() && <p className="mt-3 text-sm text-[#7a5200]">Ce navigateur ne gère pas les clés d'accès.</p>}
      <ErrorBox error={q.error || remove.error || toggle.error} />
      {q.isLoading ? <Spinner /> : keys.length > 0 && (
        <ul className="mt-4 divide-y divide-zinc-100 rounded-lg ring-1 ring-zinc-100 text-sm">{keys.map((k) => (
          <li key={k.id} className="flex items-center gap-3 px-4 py-2.5">
            <KeyRound className="size-4 shrink-0 text-brand-700" />
            <div className="min-w-0 flex-1"><div className="truncate font-medium text-zinc-900">{k.name}</div>
              <div className="text-xs text-zinc-500">Ajoutée le {dateTime(k.created)} · utilisée {ago(k.last_used)} · {ALGS[k.alg] ?? k.alg}</div></div>
            <Button size="sm" variant="ghost" aria-label={`Renommer ${k.name}`} onClick={() => { rename.reset(); setRenaming(k); }}><Pencil className="size-4" /></Button>
            <Button size="sm" variant="ghost" aria-label={`Supprimer ${k.name}`} onClick={() => remove.mutate(k.id)}><Trash2 className="size-4" /></Button>
          </li>))}</ul>)}
      <div className="mt-5 flex items-start gap-3 rounded-lg bg-zinc-50 p-4">
        {passwordOn ? <ShieldOff className="mt-0.5 size-5 shrink-0 text-zinc-500" /> : <ShieldCheck className="mt-0.5 size-5 shrink-0 text-[#0aac23]" />}
        <div className="flex-1 text-sm">
          <div className="font-medium text-zinc-900">{passwordOn ? "Connexion par mot de passe : autorisée" : "Connexion par mot de passe : désactivée"}</div>
          <p className="text-zinc-600">{passwordOn ? "Quand tes clés d'accès fonctionnent sur tes appareils, désactive le mot de passe : ton compte ne pourra plus être ouvert avec un mot de passe volé."
            : "Seules tes clés d'accès ouvrent ce compte. Si tu les perds toutes, un propriétaire de la plateforme peut te redonner un mot de passe."}</p>
        </div>
        <Button size="sm" variant={passwordOn ? "primary" : "secondary"} disabled={passwordOn && !keys.length} loading={toggle.isPending}
          title={passwordOn && !keys.length ? "Ajoute d'abord une clé d'accès" : undefined} onClick={() => toggle.mutate(!passwordOn)}>
          {passwordOn ? "Désactiver" : "Réactiver"}</Button>
      </div>
      <Modal open={name !== null} title="Ajouter une clé d'accès" onClose={() => setName(null)}>
        <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); add.mutate(); }}>
          <Field label="Nom" hint="Pour la reconnaître : l'appareil ou le gestionnaire qui la garde."><Input required maxLength={60} value={name ?? ""} onChange={(e) => setName(e.target.value)} autoFocus /></Field>
          <p className="text-sm text-zinc-600">Ton navigateur va te demander de confirmer avec ton empreinte, ton visage, ton code, ou une clé de sécurité USB. Tu peux aussi choisir un téléphone à proximité.</p>
          <ErrorBox error={add.error} />
          <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setName(null)}>Annuler</Button><Button type="submit" loading={add.isPending}><KeyRound className="size-4" />Créer la clé</Button></div>
        </form>
      </Modal>
      <Modal open={!!renaming} title="Renommer la clé d'accès" onClose={() => setRenaming(null)}>
        {renaming && <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); rename.mutate(renaming); }}>
          <Field label="Nom"><Input required maxLength={60} value={renaming.name} onChange={(e) => setRenaming({ ...renaming, name: e.target.value })} autoFocus /></Field>
          <ErrorBox error={rename.error} />
          <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setRenaming(null)}>Annuler</Button><Button type="submit" loading={rename.isPending}>Enregistrer</Button></div>
        </form>}
      </Modal>
    </Card>
  );
}

function defaultName() {
  const ua = navigator.userAgent;
  const device = /iPhone/.test(ua) ? "iPhone" : /iPad/.test(ua) ? "iPad" : /Android/.test(ua) ? "Android" : /Mac/.test(ua) ? "Mac" : /Windows/.test(ua) ? "Windows" : "Cet appareil";
  return `${device}`;
}

function download(name: string, data: BlobPart, type: string) {
  const url = URL.createObjectURL(new Blob([data], { type }));
  const a = document.createElement("a"); a.href = url; a.download = name; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
const fromB64 = (s: string) => Uint8Array.from(atob(s), (c) => c.charCodeAt(0));
const shortFp = (fp: string) => fp.slice(0, 16).replace(/(..)(?=.)/g, "$1:");

type Draft = { user_id: number; name: string; days: number; mode: "p12" | "csr"; password: string; csr: string };

// Client certificates of the platform team. With `members`, the owner manages everyone's.
export function CertsCard({ members }: { members?: Member[] }) {
  const { me } = useSession();
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ["certs"], queryFn: () => api<CertList>("/api/certs") });
  const [draft, setDraft] = useState<Draft | null>(null);
  const [made, setMade] = useState<(NewCert & { email: string }) | null>(null);
  const done = () => { qc.invalidateQueries({ queryKey: ["certs"] }); qc.invalidateQueries({ queryKey: ["staff"] }); };
  const create = useMutation({
    mutationFn: (d: Draft) => api<NewCert>("/api/certs", { method: "POST", body: { user_id: d.user_id, name: d.name, days: d.days, ...(d.mode === "csr" ? { csr: d.csr } : { password: d.password }) } }),
    onSuccess: (r, d) => { setDraft(null); setMade({ ...r, email: members?.find((m) => m.id === d.user_id)?.email ?? me?.email ?? "" }); done(); },
  });
  const revoke = useMutation({ mutationFn: (id: number) => api(`/api/certs/${id}/revoke`, { method: "POST" }), onSuccess: done });
  const rows = (q.data?.certs ?? []).filter((c) => members || c.user_id === me?.id);
  const start = () => { create.reset(); setDraft({ user_id: me!.id, name: "Ordinateur", days: 365, mode: "p12", password: "", csr: "" }); };
  const status = (c: ClientCert) => c.revoked ? <Pill tone="neutral" icon={<ShieldOff className="size-3" />}>Révoqué</Pill>
    : c.not_after && c.not_after * 1000 < Date.now() ? <Pill tone="warning" icon={<CircleAlert className="size-3" />}>Expiré</Pill>
      : c.fingerprint === q.data?.presented ? <Pill tone="good" icon={<BadgeCheck className="size-3" />}>Utilisé maintenant</Pill>
        : <Pill tone="good" icon={<ShieldCheck className="size-3" />}>Valide</Pill>;
  return (
    <Card title="Certificats clients (équipe plateforme)" action={<div className="flex gap-2">
      <a href="/api/certs/ca" className="inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-sm text-zinc-600 hover:bg-zinc-100"><Download className="size-4" />Autorité (CA)</a>
      <Button size="sm" onClick={start}><Plus className="size-4" />Nouveau certificat</Button></div>}>
      {q.data && (
        <div className={`mb-4 flex items-start gap-3 rounded-lg p-3 text-sm ${q.data.required ? "bg-brand-50" : "bg-zinc-50"}`}>
          {q.data.required ? <ShieldCheck className="mt-0.5 size-5 shrink-0 text-brand-700" /> : <ShieldOff className="mt-0.5 size-5 shrink-0 text-zinc-500" />}
          <div><div className="font-medium text-zinc-900">{q.data.required ? "Certificat exigé pour l'équipe plateforme" : "Certificat pas encore exigé"}</div>
            <p className="text-zinc-600">{q.data.required ? "Propriétaires et exploitants n'entrent qu'avec un certificat valide, en plus du mot de passe ou de la clé d'accès. Les clients ne sont pas concernés."
              : "Crée et installe un certificat pour chaque membre, vérifie qu'il est reconnu ci-dessous, puis active WEBAPP_MTLS=staff sur le serveur (voir la documentation)."}
              {" "}{q.data.presented ? (q.data.presented_known ? "Ton navigateur présente un certificat reconnu." : "Ton navigateur présente un certificat inconnu ou révoqué.") : "Ton navigateur ne présente aucun certificat sur cette adresse."}</p></div>
        </div>)}
      <ErrorBox error={q.error || revoke.error} />
      {q.isLoading ? <Spinner /> : !rows.length ? <p className="text-sm text-zinc-500">Aucun certificat pour l'instant.</p> : (
        <div className="overflow-x-auto"><table className="w-full text-left text-sm">
          <thead className="border-b border-zinc-100 text-xs uppercase tracking-wide text-zinc-500"><tr>
            {members && <th className="py-2 pr-4 font-medium">Membre</th>}<th className="py-2 pr-4 font-medium">Nom</th><th className="py-2 pr-4 font-medium">Empreinte</th>
            <th className="py-2 pr-4 font-medium">Expire</th><th className="py-2 pr-4 font-medium">État</th><th /></tr></thead>
          <tbody className="divide-y divide-zinc-100">{rows.map((c) => (
            <tr key={c.id}>{members && <td className="py-2 pr-4 text-zinc-900">{c.email}</td>}<td className="py-2 pr-4 font-medium text-zinc-900">{c.name}</td>
              <td className="py-2 pr-4 font-mono text-xs text-zinc-600" title={c.fingerprint}>{shortFp(c.fingerprint)}…</td>
              <td className="whitespace-nowrap py-2 pr-4 tabular-nums text-zinc-600">{dateTime(c.not_after)}</td><td className="py-2 pr-4">{status(c)}</td>
              <td className="py-2 text-right">{!c.revoked && <Button size="sm" variant="ghost" onClick={() => revoke.mutate(c.id)}>Révoquer</Button>}</td></tr>))}</tbody>
        </table></div>)}
      <Modal open={!!draft} title="Nouveau certificat client" onClose={() => setDraft(null)} wide>
        {draft && <form className="space-y-4" onSubmit={(e) => { e.preventDefault(); create.mutate(draft); }}>
          {members && <Field label="Pour"><Select value={draft.user_id} onChange={(e) => setDraft({ ...draft, user_id: Number(e.target.value) })}>
            {members.map((m) => <option key={m.id} value={m.id}>{m.email}</option>)}</Select></Field>}
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Nom" hint="L'appareil où il sera installé."><Input required maxLength={60} value={draft.name} onChange={(e) => setDraft({ ...draft, name: e.target.value })} /></Field>
            <Field label="Validité (jours)" hint="825 au maximum."><Input type="number" min={1} max={825} required value={draft.days} onChange={(e) => setDraft({ ...draft, days: Number(e.target.value) })} /></Field>
          </div>
          <Segmented value={draft.mode} onChange={(mode) => setDraft({ ...draft, mode })} options={[{ value: "p12", label: "Générer un fichier .p12" }, { value: "csr", label: "Signer ma demande (CSR)" }]} />
          {draft.mode === "p12" ? <>
            <Field label="Mot de passe du fichier" hint="8 caractères minimum. Il sera demandé à l'installation ; la plateforme ne garde ni ce mot de passe ni la clé privée."><Input type="password" autoComplete="new-password" required minLength={8} value={draft.password} onChange={(e) => setDraft({ ...draft, password: e.target.value })} /></Field>
          </> : <>
            <Field label="Demande de certificat (PEM)" hint="La clé privée reste sur ton poste. Par exemple : openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout moi.key -out moi.csr -subj /CN=moi">
              <TextArea required rows={6} placeholder="-----BEGIN CERTIFICATE REQUEST-----" value={draft.csr} onChange={(e) => setDraft({ ...draft, csr: e.target.value })} /></Field>
          </>}
          <ErrorBox error={create.error} />
          <div className="flex justify-end gap-2"><Button type="button" variant="secondary" onClick={() => setDraft(null)}>Annuler</Button><Button type="submit" loading={create.isPending}>Créer</Button></div>
        </form>}
      </Modal>
      <Modal open={!!made} title="Certificat prêt" onClose={() => setMade(null)}>
        {made && <div className="space-y-4 text-sm">
          <p className="text-zinc-600">Pour <span className="font-medium text-zinc-900">{made.email}</span>, valable jusqu'au {dateTime(made.not_after)}. Empreinte SHA-256 :</p>
          <p className="break-all rounded bg-zinc-50 p-2 font-mono text-xs">{made.fingerprint}</p>
          {made.p12 ? <p className="text-zinc-600">Télécharge le fichier maintenant : il n'est pas conservé. Ouvre-le sur l'appareil (double-clic sur Mac et Windows, Réglages › Sécurité sur Android et iPhone) et saisis son mot de passe. Le navigateur le proposera ensuite à l'adresse de l'équipe.</p>
            : <p className="text-zinc-600">Associe ce certificat à ta clé privée pour l'installer, par exemple : openssl pkcs12 -export -inkey moi.key -in moi.crt -out moi.p12</p>}
          <div className="flex flex-wrap justify-end gap-2">
            <Button variant="secondary" onClick={() => download("certificat.crt", made.certificate, "application/x-pem-file")}><Download className="size-4" />Certificat (.crt)</Button>
            {made.p12 && <Button onClick={() => download("certificat.p12", fromB64(made.p12!), "application/x-pkcs12")}><Download className="size-4" />Fichier .p12</Button>}
          </div>
        </div>}
      </Modal>
    </Card>
  );
}
