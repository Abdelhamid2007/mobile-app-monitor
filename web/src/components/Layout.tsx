import { useQuery, useQueryClient } from "@tanstack/react-query";
import { clsx } from "clsx";
import { Activity, BarChart3, Bell, Building2, CalendarClock, Cpu, FileText, FlaskConical, Globe, LayoutDashboard, LineChart, LogOut, Menu, PlayCircle, ScrollText, ShieldCheck, Siren, Smartphone, UserCircle, UserCog, Users, Workflow } from "lucide-react";
import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import { api, currentOrg, isStaff, setCurrentOrg } from "../lib/api";
import { useSession } from "../lib/session";

interface OrgLite { id: number; name: string; plan: string; active: boolean }

function Item({ to, icon: Icon, children, end }: { to: string; icon: typeof Activity; children: React.ReactNode; end?: boolean }) {
  return (
    <NavLink to={to} end={end} className={({ isActive }) => clsx("flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition",
      isActive ? "bg-white/10 text-white" : "text-brand-100/70 hover:bg-white/5 hover:text-white")}>
      <Icon className="size-4" />{children}
    </NavLink>
  );
}

export default function Layout() {
  const { me } = useSession();
  const qc = useQueryClient();
  const navigate = useNavigate();
  const [open, setOpen] = useState(false);
  const owner = isStaff(me?.role);
  const isOwner = me?.role === "owner";
  const [org, setOrg] = useState(currentOrg());
  const orgs = useQuery({ queryKey: ["admin-orgs-lite"], enabled: owner,
    queryFn: async () => (await api<{ clients: OrgLite[] }>("/api/admin/overview")).clients });

  const pick = (id: string) => {
    setCurrentOrg(id || null); setOrg(id);
    qc.invalidateQueries();
    navigate(id ? "/app" : "/admin");
  };
  const logout = async () => { await api("/api/logout", { method: "POST" }).catch(() => {}); setCurrentOrg(null); qc.clear(); window.location.href = "/"; };
  const clientView = !owner || !!org;

  return (
    <div className="flex min-h-full">
      <aside className={clsx("fixed inset-y-0 left-0 z-40 flex w-64 flex-col bg-brand-950 px-3 py-4 transition-transform lg:translate-x-0", open ? "translate-x-0" : "-translate-x-full")}>
        <div className="flex items-center gap-2.5 px-2 pb-5">
          <img src="/logo.svg" alt="" className="size-8" />
          <div><div className="text-sm font-semibold text-white">mobile-app-monitor</div>
            <div className="text-xs text-brand-100/60">{isOwner ? "Propriétaire" : owner ? "Exploitant" : me?.org?.name}</div></div>
        </div>
        {owner && (
          <div className="mb-4 px-1">
            <label className="mb-1 block px-1 text-[11px] font-medium uppercase tracking-wide text-brand-100/50" htmlFor="org">Espace client</label>
            <select id="org" value={org} onChange={(e) => pick(e.target.value)}
              className="w-full rounded-lg border-0 bg-white/10 px-2.5 py-2 text-sm text-white ring-1 ring-white/10 focus:ring-brand-500">
              <option value="" className="text-zinc-900">— Vue plateforme —</option>
              {orgs.data?.map((o) => <option key={o.id} value={o.id} className="text-zinc-900">{o.name}{o.active ? "" : " (suspendu)"}</option>)}
            </select>
          </div>
        )}
        <nav className="flex-1 space-y-5 overflow-y-auto" onClick={() => setOpen(false)}>
          {owner && <div className="space-y-1">
            <div className="px-3 text-[11px] font-medium uppercase tracking-wide text-brand-100/50">Plateforme</div>
            <Item to="/admin" icon={BarChart3} end>Vue d'ensemble</Item>
            <Item to="/admin/runners" icon={Cpu}>Runners</Item>
            <Item to="/admin/tests" icon={PlayCircle}>Lancer des tests IA</Item>
            <Item to="/admin/runs" icon={Smartphone}>Résultats des tests IA</Item>
            <Item to="/admin/schedules" icon={CalendarClock}>Planning</Item>
            {isOwner && <Item to="/admin/clients" icon={Building2}>Clients</Item>}
            {isOwner && <Item to="/admin/staff" icon={UserCog}>Équipe plateforme</Item>}
            <Item to="/admin/audit" icon={ScrollText}>Journal</Item>
          </div>}
          {clientView && <div className="space-y-1">
            {owner && <div className="px-3 text-[11px] font-medium uppercase tracking-wide text-brand-100/50">Client</div>}
            <Item to="/app" icon={LayoutDashboard} end>Tableau de bord</Item>
            <Item to="/app/stats" icon={LineChart}>Statistiques</Item>
            <Item to="/app/incidents" icon={Siren}>Incidents</Item>
            <Item to="/app/rum" icon={Globe}>Projets RUM</Item>
            {!owner && <Item to="/app/tests" icon={FlaskConical}>Tests IA</Item>}
            <Item to="/app/logic" icon={Workflow}>Logique métier</Item>
            <Item to="/app/reports" icon={FileText}>Rapports</Item>
            <Item to="/app/settings" icon={Bell}>Alertes et page d'état</Item>
            <Item to="/app/team" icon={Users}>Équipe</Item>
          </div>}
        </nav>
        <div className="space-y-1 border-t border-white/10 pt-3">
          <Item to="/account" icon={UserCircle}>{me?.email}</Item>
          <button onClick={logout} className="flex w-full items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium text-brand-100/70 hover:bg-white/5 hover:text-white">
            <LogOut className="size-4" />Se déconnecter</button>
        </div>
      </aside>
      {open && <div className="fixed inset-0 z-30 bg-black/30 lg:hidden" onClick={() => setOpen(false)} />}
      <div className="flex min-w-0 flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-20 flex items-center gap-3 border-b border-zinc-200 bg-white/80 px-4 py-3 backdrop-blur lg:hidden">
          <button onClick={() => setOpen(true)} aria-label="Menu" className="rounded-md p-1.5 hover:bg-zinc-100"><Menu className="size-5" /></button>
          <img src="/logo.svg" alt="" className="size-6" /><span className="text-sm font-semibold">mobile-app-monitor</span>
        </header>
        {owner && org && (
          <div className="flex items-center gap-2 border-b border-amber-200 bg-amber-50 px-6 py-2 text-sm text-amber-900">
            <ShieldCheck className="size-4" />Tu consultes l'espace de <strong>{orgs.data?.find((o) => String(o.id) === org)?.name}</strong> en tant que {isOwner ? "propriétaire" : "exploitant"}.
            <button className="ml-auto font-medium underline" onClick={() => pick("")}>Revenir à la vue plateforme</button>
          </div>
        )}
        <main className="mx-auto w-full max-w-7xl flex-1 px-4 py-8 sm:px-6 lg:px-8"><Outlet /></main>
      </div>
    </div>
  );
}

