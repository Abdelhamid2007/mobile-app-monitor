import { useQuery } from "@tanstack/react-query";
import { clsx } from "clsx";
import { ArrowLeft } from "lucide-react";
import { Link, NavLink, Outlet, useParams } from "react-router-dom";
import { ErrorBox, PageHeader, Spinner } from "../../components/ui";
import { scoped, type RumProject } from "../../lib/api";

// Tabs of a RUM project. Add a tab here: { to: "health", label: "Data Health" }
export const PROJECT_TABS: { to: string; label: string }[] = [
  { to: "", label: "Vue d'ensemble" },
  { to: "sessions", label: "Sessions" },
  { to: "health", label: "Data Health" },
  { to: "settings", label: "Installation et réglages" },
];

export function useProject() {
  const { projectId } = useParams();
  return useQuery({ queryKey: ["rum-project", projectId], queryFn: () => scoped<RumProject>(`/api/projects/${projectId}`) });
}

export default function ProjectLayout() {
  const q = useProject();
  if (q.isLoading) return <Spinner />;
  if (q.error || !q.data) return <ErrorBox error={q.error || "Projet introuvable."} />;
  return (
    <>
      <Link to="/app/rum" className="mb-3 inline-flex items-center gap-1 text-sm text-zinc-500 hover:text-zinc-800"><ArrowLeft className="size-4" />Projets RUM</Link>
      <PageHeader title={q.data.name} subtitle={q.data.allowed_domains.join(", ")} />
      <nav className="-mt-2 mb-6 flex gap-1 border-b border-zinc-200">
        {PROJECT_TABS.map((t) => (
          <NavLink key={t.to} to={t.to} end className={({ isActive }) => clsx("-mb-px border-b-2 px-3 py-2 text-sm font-medium",
            isActive ? "border-brand-700 text-zinc-900" : "border-transparent text-zinc-500 hover:text-zinc-800")}>{t.label}</NavLink>
        ))}
      </nav>
      <Outlet />
    </>
  );
}
