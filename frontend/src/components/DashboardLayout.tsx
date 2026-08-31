import {
  Bell,
  CreditCard,
  Database,
  GitBranch,
  LayoutGrid,
  LogOut,
  type LucideIcon,
  Menu,
  MessageSquare,
  ShieldCheck,
  Terminal,
  Users,
  X,
} from "lucide-react";
import type { ReactNode } from "react";
import { useState } from "react";
import { NavLink, useNavigate } from "react-router-dom";
import { clsx } from "clsx";
import { authApi } from "../lib/authApi";
import { useAuthStore } from "../stores/authStore";

interface NavItem {
  to: string;
  label: string;
  icon: LucideIcon;
}

interface NavGroup {
  label: string;
  items: NavItem[];
}

const NAV_GROUPS: NavGroup[] = [
  { label: "Overview", items: [{ to: "/dashboard", label: "Dashboard", icon: LayoutGrid }] },
  { label: "Database", items: [{ to: "/dashboard/databases", label: "Databases", icon: Database }] },
  {
    label: "Analysis",
    items: [
      { to: "/dashboard/queries", label: "Query analyzer", icon: Terminal },
      { to: "/dashboard/alerts", label: "Alerts", icon: Bell },
    ],
  },
  {
    label: "Workspace",
    items: [
      { to: "/dashboard/team", label: "Team", icon: Users },
      { to: "/dashboard/billing", label: "Billing", icon: CreditCard },
    ],
  },
  {
    label: "Integrations",
    items: [
      { to: "/dashboard/github", label: "GitHub", icon: GitBranch },
      { to: "/dashboard/slack", label: "Slack", icon: MessageSquare },
    ],
  },
];

function NavLinkRow({ item, onNavigate }: { item: NavItem; onNavigate?: () => void }) {
  const Icon = item.icon;
  return (
    <NavLink
      to={item.to}
      end={item.to === "/dashboard"}
      onClick={onNavigate}
      className={({ isActive }) =>
        clsx(
          "group relative flex items-center gap-2.5 rounded-md px-2.5 py-1.5 text-sm font-medium transition-colors",
          isActive ? "bg-ink-800 text-ink-50" : "text-ink-400 hover:bg-ink-800/60 hover:text-ink-100",
        )
      }
    >
      {({ isActive }) => (
        <>
          <span
            className={clsx(
              "absolute left-0 top-1/2 h-4 w-0.5 -translate-y-1/2 rounded-full bg-brand-400 transition-opacity",
              isActive ? "opacity-100" : "opacity-0",
            )}
          />
          <Icon className={clsx("h-4 w-4 shrink-0", isActive ? "text-brand-400" : "text-ink-500 group-hover:text-ink-300")} />
          {item.label}
        </>
      )}
    </NavLink>
  );
}

function SidebarContent({ onNavigate }: { onNavigate?: () => void }) {
  const navigate = useNavigate();
  const user = useAuthStore((s) => s.user);
  const refreshToken = useAuthStore((s) => s.refreshToken);
  const clear = useAuthStore((s) => s.clear);

  const handleLogout = async () => {
    if (refreshToken) {
      try {
        await authApi.logout(refreshToken);
      } catch {
        // best-effort — clear local session regardless
      }
    }
    clear();
    navigate("/login");
  };

  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-2 px-4 py-5">
        <span className="flex h-6 w-6 items-center justify-center rounded bg-brand-500 text-xs font-bold text-ink-950">Q</span>
        <span className="text-sm font-semibold tracking-tight text-ink-50">QueryPilot</span>
      </div>

      <nav className="flex-1 space-y-6 overflow-y-auto px-3 pb-4">
        {NAV_GROUPS.map((group) => (
          <div key={group.label}>
            <p className="px-2.5 pb-1.5 text-[10px] font-semibold uppercase tracking-widest text-ink-500">{group.label}</p>
            <div className="flex flex-col gap-0.5">
              {group.items.map((item) => (
                <NavLinkRow key={item.to} item={item} onNavigate={onNavigate} />
              ))}
            </div>
          </div>
        ))}

        {user?.is_superadmin && (
          <div>
            <p className="px-2.5 pb-1.5 text-[10px] font-semibold uppercase tracking-widest text-ink-500">System</p>
            <div className="flex flex-col gap-0.5">
              <NavLinkRow item={{ to: "/dashboard/admin", label: "Admin", icon: ShieldCheck }} onNavigate={onNavigate} />
            </div>
          </div>
        )}
      </nav>

      <div className="border-t border-ink-800 px-3 py-3">
        <div className="flex items-center justify-between rounded-md px-2 py-2">
          <div className="min-w-0">
            <p className="truncate text-xs font-medium text-ink-200">{user?.email}</p>
          </div>
          <button
            onClick={handleLogout}
            title="Log out"
            className="shrink-0 rounded-md p-1.5 text-ink-500 transition-colors hover:bg-ink-800 hover:text-ink-100"
          >
            <LogOut className="h-4 w-4" />
          </button>
        </div>
      </div>
    </div>
  );
}

export function DashboardLayout({ children }: { children: ReactNode }) {
  const [mobileOpen, setMobileOpen] = useState(false);

  return (
    <div className="min-h-screen bg-ink-950">
      {/* Desktop sidebar */}
      <aside className="fixed inset-y-0 left-0 z-30 hidden w-60 border-r border-ink-800 bg-ink-900/60 backdrop-blur lg:block">
        <SidebarContent />
      </aside>

      {/* Mobile top bar + off-canvas sidebar */}
      <div className="sticky top-0 z-40 flex items-center justify-between border-b border-ink-800 bg-ink-950/95 px-4 py-3 backdrop-blur lg:hidden">
        <div className="flex items-center gap-2">
          <span className="flex h-6 w-6 items-center justify-center rounded bg-brand-500 text-xs font-bold text-ink-950">Q</span>
          <span className="text-sm font-semibold text-ink-50">QueryPilot</span>
        </div>
        <button onClick={() => setMobileOpen(true)} className="rounded-md p-1.5 text-ink-300 hover:bg-ink-800">
          <Menu className="h-5 w-5" />
        </button>
      </div>
      {mobileOpen && (
        <div className="fixed inset-0 z-50 lg:hidden">
          <div className="absolute inset-0 bg-black/60" onClick={() => setMobileOpen(false)} />
          <aside className="absolute inset-y-0 left-0 w-64 border-r border-ink-800 bg-ink-900">
            <button
              onClick={() => setMobileOpen(false)}
              className="absolute right-3 top-4 rounded-md p-1.5 text-ink-400 hover:bg-ink-800"
            >
              <X className="h-4 w-4" />
            </button>
            <SidebarContent onNavigate={() => setMobileOpen(false)} />
          </aside>
        </div>
      )}

      <main className="px-4 py-8 sm:px-6 lg:ml-60 lg:px-10">
        <div className="mx-auto max-w-6xl">{children}</div>
      </main>
    </div>
  );
}
