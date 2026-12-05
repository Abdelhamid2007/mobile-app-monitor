import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import { useSession } from "./lib/session";
import Account from "./pages/Account";
import Dashboard from "./pages/Dashboard";
import Incidents from "./pages/Incidents";
import Login from "./pages/Login";
import MonitorDetail from "./pages/MonitorDetail";
import MonitorForm from "./pages/MonitorForm";
import Reports from "./pages/Reports";
import SettingsPage from "./pages/Settings";
import Team from "./pages/Team";
import AdminAudit from "./pages/admin/Audit";
import AdminClients from "./pages/admin/Clients";
import AdminOverview from "./pages/admin/Overview";
import AdminTests from "./pages/admin/Tests";
import { currentOrg } from "./lib/api";

// The owner works inside a client's space only after choosing one
function Client({ owner, children }: { owner: boolean; children: ReactNode }) {
  return owner && !currentOrg() ? <Navigate to="/admin" replace /> : <>{children}</>;
}

export default function App() {
  const { me, loading } = useSession();
  if (loading) return <Spinner />;
  if (!me) return <Routes><Route path="*" element={<Login />} /></Routes>;
  const owner = me.role === "owner";
  const home = owner && !currentOrg() ? "/admin" : "/app";
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Navigate to={home} replace />} />
        <Route path="/app" element={<Client owner={owner}><Dashboard /></Client>} />
        <Route path="/app/monitors/new" element={<Client owner={owner}><MonitorForm /></Client>} />
        <Route path="/app/monitors/:id" element={<Client owner={owner}><MonitorDetail /></Client>} />
        <Route path="/app/monitors/:id/edit" element={<Client owner={owner}><MonitorForm /></Client>} />
        <Route path="/app/incidents" element={<Client owner={owner}><Incidents /></Client>} />
        <Route path="/app/reports" element={<Client owner={owner}><Reports /></Client>} />
        <Route path="/app/settings" element={<Client owner={owner}><SettingsPage /></Client>} />
        <Route path="/app/team" element={<Client owner={owner}><Team /></Client>} />
        <Route path="/account" element={<Account />} />
        {owner && <>
          <Route path="/admin" element={<AdminOverview />} />
          <Route path="/admin/clients" element={<AdminClients />} />
          <Route path="/admin/tests" element={<AdminTests />} />
          <Route path="/admin/audit" element={<AdminAudit />} />
        </>}
        <Route path="*" element={<Navigate to={home} replace />} />
      </Route>
    </Routes>
  );
}
