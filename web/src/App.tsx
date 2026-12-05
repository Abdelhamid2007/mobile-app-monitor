import type { ReactNode } from "react";
import { Navigate, Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import { Spinner } from "./components/ui";
import { useSession } from "./lib/session";
import Account from "./pages/Account";
import Dashboard from "./pages/Dashboard";
import Incidents from "./pages/Incidents";
import Login from "./pages/Login";
import LogicRunReport from "./pages/logic/RunReport";
import LogicSuite from "./pages/logic/Suite";
import LogicSuites from "./pages/logic/Suites";
import MonitorDetail from "./pages/MonitorDetail";
import MonitorForm from "./pages/MonitorForm";
import Reports from "./pages/Reports";
import SettingsPage from "./pages/Settings";
import Team from "./pages/Team";
import AdminAudit from "./pages/admin/Audit";
import AdminClients from "./pages/admin/Clients";
import AdminOverview from "./pages/admin/Overview";
import AdminTests from "./pages/admin/Tests";
import RunDetail from "./pages/ops/RunDetail";
import Runners from "./pages/ops/Runners";
import Runs from "./pages/ops/Runs";
import Schedules from "./pages/ops/Schedules";
import Staff from "./pages/ops/Staff";
import Stats from "./pages/Stats";
import RumProjectLayout from "./pages/rum/ProjectLayout";
import RumProjectOverview from "./pages/rum/ProjectOverview";
import RumProjectSessions from "./pages/rum/ProjectSessions";
import RumProjectSettings from "./pages/rum/ProjectSettings";
import RumProjects from "./pages/rum/Projects";
import RumDataHealth from "./pages/rum/DataHealth";
import { currentOrg, isStaff } from "./lib/api";

// The platform team works inside a client's space only after choosing one
function Client({ owner, children }: { owner: boolean; children: ReactNode }) {
  return owner && !currentOrg() ? <Navigate to="/admin" replace /> : <>{children}</>;
}

export default function App() {
  const { me, loading } = useSession();
  if (loading) return <Spinner />;
  if (!me) return <Routes><Route path="*" element={<Login />} /></Routes>;
  const owner = isStaff(me.role);
  const home = owner && !currentOrg() ? "/admin" : "/app";
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Navigate to={home} replace />} />
        <Route path="/app" element={<Client owner={owner}><Dashboard /></Client>} />
        <Route path="/app/monitors/new" element={<Client owner={owner}><MonitorForm /></Client>} />
        <Route path="/app/monitors/:id" element={<Client owner={owner}><MonitorDetail /></Client>} />
        <Route path="/app/monitors/:id/edit" element={<Client owner={owner}><MonitorForm /></Client>} />
        <Route path="/app/rum" element={<Client owner={owner}><RumProjects /></Client>} />
        <Route path="/app/rum/:projectId" element={<Client owner={owner}><RumProjectLayout /></Client>}>
          <Route index element={<RumProjectOverview />} />
          <Route path="sessions" element={<RumProjectSessions />} />
          <Route path="health" element={<RumDataHealth />} />
          <Route path="settings" element={<RumProjectSettings />} />
        </Route>
        <Route path="/app/incidents" element={<Client owner={owner}><Incidents /></Client>} />
        <Route path="/app/stats" element={<Client owner={owner}><Stats /></Client>} />
        {!owner && <Route path="/app/tests" element={<Runs />} />}
        {!owner && <Route path="/app/tests/:id" element={<RunDetail />} />}
        <Route path="/app/logic" element={<Client owner={owner}><LogicSuites /></Client>} />
        <Route path="/app/logic/runs/:id" element={<Client owner={owner}><LogicRunReport /></Client>} />
        <Route path="/app/logic/:id" element={<Client owner={owner}><LogicSuite /></Client>} />
        <Route path="/app/reports" element={<Client owner={owner}><Reports /></Client>} />
        <Route path="/app/settings" element={<Client owner={owner}><SettingsPage /></Client>} />
        <Route path="/app/team" element={<Client owner={owner}><Team /></Client>} />
        <Route path="/account" element={<Account />} />
        {owner && <>
          <Route path="/admin" element={<AdminOverview />} />
          {me.role === "owner" && <Route path="/admin/clients" element={<AdminClients />} />}
          {me.role === "owner" && <Route path="/admin/staff" element={<Staff />} />}
          <Route path="/admin/tests" element={<AdminTests />} />
          <Route path="/admin/runners" element={<Runners />} />
          <Route path="/admin/runs" element={<Runs />} />
          <Route path="/admin/runs/:id" element={<RunDetail />} />
          <Route path="/admin/schedules" element={<Schedules />} />
          <Route path="/admin/audit" element={<AdminAudit />} />
        </>}
        <Route path="*" element={<Navigate to={home} replace />} />
      </Route>
    </Routes>
  );
}
