import { useState } from "react";
import { NavLink, Outlet, useNavigate } from "react-router-dom";
import {
  Activity,
  BarChart3,
  Boxes,
  GitBranch,
  KeyRound,
  LayoutDashboard,
  LogOut,
  Menu,
  Play,
  Scale,
  Server,
  Settings,
  Wallet,
  X,
} from "lucide-react";
import { useAuth } from "./auth-context";

const NAV_ITEMS = [
  { to: "/", label: "Overview", icon: LayoutDashboard, end: true },
  { to: "/playground", label: "Playground", icon: Play },
  { to: "/providers", label: "Providers", icon: Server },
  { to: "/models", label: "Models", icon: Boxes },
  { to: "/routing", label: "Routing", icon: GitBranch },
  { to: "/api-keys", label: "API Keys", icon: KeyRound },
  { to: "/budgets", label: "Budgets", icon: Wallet },
  { to: "/usage", label: "Usage Analytics", icon: BarChart3 },
  { to: "/benchmarks", label: "Benchmarks", icon: Scale },
  { to: "/requests", label: "Request History", icon: Activity },
  { to: "/settings", label: "Org Settings", icon: Settings },
];

export function AppLayout() {
  const { user, activeOrgId, setActiveOrgId, logout } = useAuth();
  const [sidebarOpen, setSidebarOpen] = useState(false);
  const navigate = useNavigate();

  const handleLogout = async () => {
    await logout();
    navigate("/login");
  };

  const sidebarContent = (
    <div className="flex h-full flex-col bg-slate-950 text-slate-200">
      <div className="flex items-center justify-between border-b border-slate-800 px-5 py-4">
        <div className="flex items-center gap-2.5">
          <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-indigo-600 text-sm font-bold text-white">
            M
          </div>
          <div>
            <p className="text-sm font-semibold leading-tight text-white">ModelMesh</p>
            <p className="text-[11px] text-slate-400">LLM Gateway</p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => setSidebarOpen(false)}
          aria-label="Close navigation"
          className="rounded p-1 text-slate-400 hover:bg-slate-800 lg:hidden"
        >
          <X className="h-5 w-5" />
        </button>
      </div>

      {user && user.memberships.length > 0 ? (
        <div className="border-b border-slate-800 px-4 py-3">
          <label
            htmlFor="org-switcher"
            className="mb-1 block text-[10px] font-semibold uppercase tracking-wider text-slate-400"
          >
            Organization
          </label>
          <select
            id="org-switcher"
            value={activeOrgId ?? ""}
            onChange={(e) => setActiveOrgId(e.target.value)}
            className="w-full rounded-lg border border-slate-700 bg-slate-900 px-2.5 py-1.5 text-xs text-slate-100 focus:border-indigo-500 focus:outline-none"
          >
            {user.memberships.map((m) => (
              <option key={m.organization_id} value={m.organization_id}>
                {m.organization_name} ({m.role})
              </option>
            ))}
          </select>
        </div>
      ) : null}

      <nav aria-label="Main navigation" className="flex-1 space-y-1 overflow-y-auto px-3 py-4">
        {NAV_ITEMS.map(({ to, label, icon: Icon, end }) => (
          <NavLink
            key={to}
            to={to}
            end={end}
            onClick={() => setSidebarOpen(false)}
            className={({ isActive }) =>
              `flex items-center gap-3 rounded-lg px-3 py-2 text-sm font-medium transition ${
                isActive
                  ? "bg-indigo-600 text-white"
                  : "text-slate-300 hover:bg-slate-800/80 hover:text-white"
              }`
            }
          >
            <Icon className="h-4 w-4 shrink-0" />
            <span>{label}</span>
          </NavLink>
        ))}
      </nav>

      <div className="border-t border-slate-800 p-4">
        <div className="mb-3 truncate">
          <p className="truncate text-xs font-medium text-white">{user?.full_name}</p>
          <p className="truncate text-[11px] text-slate-400">{user?.email}</p>
        </div>
        <button
          type="button"
          onClick={() => void handleLogout()}
          className="flex w-full items-center justify-center gap-2 rounded-lg border border-slate-700 px-3 py-1.5 text-xs font-medium text-slate-200 transition hover:bg-slate-800"
        >
          <LogOut className="h-3.5 w-3.5" />
          Sign out
        </button>
      </div>
    </div>
  );

  return (
    <div className="flex min-h-screen bg-slate-50">
      <aside className="hidden w-64 shrink-0 lg:fixed lg:inset-y-0 lg:block">{sidebarContent}</aside>

      {sidebarOpen ? (
        <div className="fixed inset-0 z-40 flex lg:hidden">
          <div className="w-64">{sidebarContent}</div>
          <button
            type="button"
            aria-label="Dismiss sidebar"
            className="flex-1 bg-slate-950/50"
            onClick={() => setSidebarOpen(false)}
          />
        </div>
      ) : null}

      <div className="flex flex-1 flex-col lg:pl-64">
        <header className="sticky top-0 z-20 flex h-14 items-center gap-3 border-b border-slate-200 bg-white px-4 lg:hidden">
          <button
            type="button"
            onClick={() => setSidebarOpen(true)}
            aria-label="Open navigation"
            className="rounded-lg p-1.5 text-slate-600 hover:bg-slate-100"
          >
            <Menu className="h-5 w-5" />
          </button>
          <span className="text-sm font-semibold text-slate-900">ModelMesh</span>
        </header>

        <main className="mx-auto w-full max-w-7xl flex-1 p-4 sm:p-6 lg:p-8">
          <Outlet />
        </main>
      </div>
    </div>
  );
}
