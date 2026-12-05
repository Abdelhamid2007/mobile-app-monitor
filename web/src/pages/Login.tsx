import { useQueryClient } from "@tanstack/react-query";
import { Activity, BellRing, KeyRound, LineChart } from "lucide-react";
import { useState } from "react";
import { api, setCsrf } from "../lib/api";
import { getPasskey, passkeysSupported, type GetOptions } from "../lib/passkeys";
import { Button, ErrorBox, Field, Input } from "../components/ui";

export default function Login() {
  const qc = useQueryClient();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState<unknown>(null);
  const [busy, setBusy] = useState(false);
  const [keyBusy, setKeyBusy] = useState(false);
  const withPasskey = async () => {
    setKeyBusy(true); setError(null);
    try {
      const options = await api<GetOptions>("/api/login/passkey/options", { method: "POST" });
      const credential = await getPasskey(options);
      const r = await api<{ csrf: string }>("/api/login/passkey", { method: "POST", body: { credential } });
      setCsrf(r.csrf); await qc.invalidateQueries({ queryKey: ["me"] });
    } catch (err) { setError(err); } finally { setKeyBusy(false); }
  };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setError(null);
    try {
      const r = await api<{ csrf: string }>("/api/login", { method: "POST", body: { email, password } });
      setCsrf(r.csrf); await qc.invalidateQueries({ queryKey: ["me"] });
    } catch (err) { setError(err); } finally { setBusy(false); }
  };
  return (
    <div className="grid min-h-full lg:grid-cols-2">
      <div className="relative hidden overflow-hidden bg-brand-950 p-12 text-white lg:flex lg:flex-col lg:justify-between">
        <div className="flex items-center gap-3"><img src="/logo.svg" alt="" className="size-10" /><span className="text-lg font-semibold">mobile-app-monitor</span></div>
        <div className="max-w-md">
          <h1 className="text-4xl font-semibold leading-tight">Vos sites et applications, surveillés depuis le Maroc.</h1>
          <ul className="mt-8 space-y-4 text-brand-100/80">
            <li className="flex gap-3"><Activity className="size-5 text-brand-400" />Disponibilité et temps de réponse, minute par minute</li>
            <li className="flex gap-3"><LineChart className="size-5 text-brand-400" />Scénarios rejoués sur écrans mobiles, avec scripts JavaScript</li>
            <li className="flex gap-3"><BellRing className="size-5 text-brand-400" />Alertes par e-mail et WhatsApp, rapports mensuels</li>
          </ul>
        </div>
        <p className="text-sm text-brand-100/50">Heures affichées : Africa/Casablanca</p>
        <div className="pointer-events-none absolute -right-24 -top-24 size-96 rounded-full bg-brand-500/10 blur-3xl" />
      </div>
      <div className="flex items-center justify-center p-6">
        <form onSubmit={submit} className="w-full max-w-sm space-y-5">
          <div className="lg:hidden flex items-center gap-2"><img src="/logo.svg" alt="" className="size-8" /><span className="font-semibold">mobile-app-monitor</span></div>
          <div><h2 className="text-2xl font-semibold">Connexion</h2><p className="mt-1 text-sm text-zinc-500">Accède à ton espace de supervision.</p></div>
          <Field label="E-mail"><Input type="email" autoComplete="username webauthn" required value={email} onChange={(e) => setEmail(e.target.value)} autoFocus /></Field>
          <Field label="Mot de passe"><Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} /></Field>
          <ErrorBox error={error} />
          <Button type="submit" className="w-full" loading={busy}>Se connecter</Button>
          {passkeysSupported() && <>
            <div className="flex items-center gap-3 text-xs text-zinc-400"><span className="h-px flex-1 bg-zinc-200" />ou<span className="h-px flex-1 bg-zinc-200" /></div>
            <Button type="button" variant="secondary" className="w-full" loading={keyBusy} onClick={withPasskey}><KeyRound className="size-4" />Se connecter avec une clé d'accès</Button>
            <p className="text-center text-xs text-zinc-500">Empreinte, visage ou code de ton téléphone ou ordinateur, sans mot de passe.</p>
          </>}
        </form>
      </div>
    </div>
  );
}
