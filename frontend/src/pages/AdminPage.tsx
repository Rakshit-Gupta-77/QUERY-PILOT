import { useQuery, useQueryClient } from "@tanstack/react-query";
import { clsx } from "clsx";
import { useState } from "react";
import type { ReactNode } from "react";
import { DashboardLayout } from "../components/DashboardLayout";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { PageHeader } from "../components/ui/PageHeader";
import { StatTile } from "../components/ui/StatTile";
import { adminApi } from "../lib/adminApi";
import { extractErrorMessage } from "../lib/apiClient";
import { useAuthStore } from "../stores/authStore";

const TABS = [
  "Overview",
  "Users",
  "Workspaces",
  "Revenue",
  "AI usage",
  "Connections",
  "Agents",
  "Failed integrations",
  "Alerts",
  "Errors",
  "Audit log",
] as const;
type Tab = (typeof TABS)[number];

function SectionTable({ headers, children }: { headers: string[]; children: ReactNode }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-ink-700">
      <table className="w-full text-left text-xs">
        <thead className="bg-ink-900/60">
          <tr className="text-ink-500">
            {headers.map((h) => (
              <th key={h} className="px-3 py-2 font-medium uppercase tracking-wide">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-ink-800">{children}</tbody>
      </table>
    </div>
  );
}

function statusTone(status: string): "green" | "red" | "amber" | "slate" {
  if (status === "SUCCESS" || status === "CONNECTED") return "green";
  if (status === "FAILED" || status === "DISCONNECTED") return "red";
  if (status === "PENDING") return "amber";
  return "slate";
}

function OverviewTab() {
  const { data } = useQuery({ queryKey: ["admin-system-health"], queryFn: adminApi.systemHealth });
  if (!data) return <p className="text-sm text-ink-400">◌ Loading...</p>;
  return (
    <div className="grid grid-cols-2 gap-4 md:grid-cols-4">
      <StatTile label="Total users" value={data.total_users} />
      <StatTile label="Active users" value={data.active_users} tone="green" />
      <StatTile label="Workspaces" value={data.total_workspaces} />
      <StatTile label="Active subscriptions" value={data.active_subscriptions} tone="green" />
      <StatTile label="Trialing subscriptions" value={data.trialing_subscriptions} />
      <StatTile label="Database connections" value={data.total_database_connections} />
      <StatTile label="Failed connections" value={data.failed_database_connections} tone={data.failed_database_connections > 0 ? "red" : "default"} />
      <StatTile label="Private agents" value={data.total_agents} />
      <StatTile label="Unread alerts" value={data.unread_alerts} tone={data.unread_alerts > 0 ? "red" : "default"} />
      <StatTile label="Errors (24h)" value={data.errors_last_24h} tone={data.errors_last_24h > 0 ? "red" : "default"} />
    </div>
  );
}

function UsersTab() {
  const queryClient = useQueryClient();
  const [search, setSearch] = useState("");
  const [busyId, setBusyId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const { data } = useQuery({
    queryKey: ["admin-users", search],
    queryFn: () => adminApi.listUsers({ search: search || undefined, limit: 100 }),
  });

  const handleToggle = async (userId: string, suspended: boolean) => {
    setBusyId(userId);
    setError(null);
    try {
      if (suspended) await adminApi.unsuspendUser(userId);
      else await adminApi.suspendUser(userId);
      queryClient.invalidateQueries({ queryKey: ["admin-users"] });
    } catch (e) {
      setError(extractErrorMessage(e, "Could not update this user."));
    } finally {
      setBusyId(null);
    }
  };

  return (
    <div className="flex flex-col gap-3">
      <input
        className="w-64 rounded-md border border-ink-600 bg-ink-900 px-3 py-1.5 text-sm text-ink-50 placeholder:text-ink-500"
        placeholder="Search by email"
        value={search}
        onChange={(e) => setSearch(e.target.value)}
      />
      {error && <p className="text-sm text-red-400">{error}</p>}
      <SectionTable headers={["Email", "Name", "Workspaces", "Verified", "Status", "Admin", "Joined", ""]}>
        {data?.items.map((u) => (
          <tr key={u.id}>
            <td className="px-3 py-2 text-ink-50">{u.email}</td>
            <td className="px-3 py-2 text-ink-400">{u.full_name ?? "—"}</td>
            <td className="px-3 py-2 text-ink-400">{u.workspace_count}</td>
            <td className="px-3 py-2 text-ink-400">{u.email_verified ? "Yes" : "No"}</td>
            <td className="px-3 py-2">
              <Badge tone={u.is_active ? "green" : "red"}>{u.is_active ? "Active" : "Suspended"}</Badge>
            </td>
            <td className="px-3 py-2 text-ink-400">{u.is_superadmin ? "Yes" : ""}</td>
            <td className="px-3 py-2 text-ink-500">{new Date(u.created_at).toLocaleDateString()}</td>
            <td className="px-3 py-2">
              <Button
                variant={u.is_active ? "danger" : "secondary"}
                onClick={() => handleToggle(u.id, !u.is_active)}
                loading={busyId === u.id}
              >
                {u.is_active ? "Suspend" : "Unsuspend"}
              </Button>
            </td>
          </tr>
        ))}
      </SectionTable>
    </div>
  );
}

function WorkspacesTab() {
  const { data } = useQuery({ queryKey: ["admin-workspaces"], queryFn: () => adminApi.listWorkspaces({ limit: 100 }) });
  return (
    <SectionTable headers={["Name", "Slug", "Members", "Plan", "Subscription", "Created"]}>
      {data?.items.map((w) => (
        <tr key={w.id}>
          <td className="px-3 py-2 text-ink-50">{w.name}</td>
          <td className="px-3 py-2 text-ink-500">{w.slug}</td>
          <td className="px-3 py-2 text-ink-400">{w.member_count}</td>
          <td className="px-3 py-2 text-ink-400">{w.plan_name ?? "—"}</td>
          <td className="px-3 py-2 text-ink-400">{w.subscription_status ?? "—"}</td>
          <td className="px-3 py-2 text-ink-500">{new Date(w.created_at).toLocaleDateString()}</td>
        </tr>
      ))}
    </SectionTable>
  );
}

function RevenueTab() {
  const { data } = useQuery({ queryKey: ["admin-subscriptions"], queryFn: adminApi.subscriptionOverview });
  if (!data) return <p className="text-sm text-ink-400">◌ Loading...</p>;
  return (
    <div className="flex flex-col gap-4">
      <StatTile label="MRR" value={`$${(data.mrr_cents / 100).toFixed(2)}`} tone="green" />
      <SectionTable headers={["Plan", "Status", "Count"]}>
        {Object.entries(data.by_plan).flatMap(([planKey, entry]) =>
          Object.entries(entry.by_status).map(([status, count]) => (
            <tr key={`${planKey}-${status}`}>
              <td className="px-3 py-2 text-ink-50">{entry.plan_name}</td>
              <td className="px-3 py-2 text-ink-400">{status}</td>
              <td className="px-3 py-2 text-ink-400">{count}</td>
            </tr>
          )),
        )}
      </SectionTable>
    </div>
  );
}

function AIUsageTab() {
  const { data } = useQuery({ queryKey: ["admin-ai-usage"], queryFn: () => adminApi.aiUsageOverview(30) });
  return (
    <div className="flex flex-col gap-3">
      <p className="text-xs text-ink-500">Since {data ? new Date(data.since).toLocaleDateString() : "—"}</p>
      <SectionTable headers={["Model", "Recommendations", "Input tokens", "Output tokens", "Est. cost"]}>
        {data?.by_model.map((m) => (
          <tr key={m.model}>
            <td className="px-3 py-2 font-mono text-ink-50">{m.model}</td>
            <td className="px-3 py-2 text-ink-400">{m.recommendation_count.toLocaleString()}</td>
            <td className="px-3 py-2 text-ink-400">{m.input_tokens.toLocaleString()}</td>
            <td className="px-3 py-2 text-ink-400">{m.output_tokens.toLocaleString()}</td>
            <td className="px-3 py-2 font-medium text-brand-400">${m.estimated_cost_usd.toFixed(4)}</td>
          </tr>
        ))}
      </SectionTable>
    </div>
  );
}

function ConnectionsTab() {
  const { data } = useQuery({
    queryKey: ["admin-connections"],
    queryFn: () => adminApi.listDatabaseConnections({ limit: 100 }),
  });
  return (
    <SectionTable headers={["Name", "Host", "Workspace", "Mode", "Status", "Created"]}>
      {data?.items.map((c) => (
        <tr key={c.id}>
          <td className="px-3 py-2 text-ink-50">{c.name}</td>
          <td className="px-3 py-2 font-mono text-ink-500">{c.host}</td>
          <td className="px-3 py-2 text-ink-400">{c.workspace_name}</td>
          <td className="px-3 py-2 text-ink-400">{c.connection_mode}</td>
          <td className="px-3 py-2">
            <Badge tone={statusTone(c.last_test_status)}>{c.last_test_status}</Badge>
          </td>
          <td className="px-3 py-2 text-ink-500">{new Date(c.created_at).toLocaleDateString()}</td>
        </tr>
      ))}
    </SectionTable>
  );
}

function AgentsTab() {
  const { data } = useQuery({ queryKey: ["admin-agents"], queryFn: adminApi.listAgents });
  return (
    <SectionTable headers={["Connection", "Workspace", "Status", "Version", "Last seen"]}>
      {data?.map((a) => (
        <tr key={a.id}>
          <td className="px-3 py-2 text-ink-50">{a.connection_name}</td>
          <td className="px-3 py-2 text-ink-400">{a.workspace_name}</td>
          <td className="px-3 py-2">
            <Badge tone={statusTone(a.status)}>{a.status}</Badge>
          </td>
          <td className="px-3 py-2 font-mono text-ink-400">{a.agent_version ?? "—"}</td>
          <td className="px-3 py-2 text-ink-500">{a.last_seen_at ? new Date(a.last_seen_at).toLocaleString() : "Never"}</td>
        </tr>
      ))}
    </SectionTable>
  );
}

function FailedIntegrationsTab() {
  const { data } = useQuery({ queryKey: ["admin-failed-integrations"], queryFn: adminApi.failedIntegrations });
  return (
    <div className="flex flex-col gap-6">
      <div>
        <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-widest text-ink-500">Failed database connections</h3>
        {data && data.failed_connections.length === 0 && <p className="text-sm text-ink-400">None.</p>}
        {data && data.failed_connections.length > 0 && (
          <SectionTable headers={["Name", "Workspace", "Host"]}>
            {data.failed_connections.map((c) => (
              <tr key={c.id}>
                <td className="px-3 py-2 text-ink-50">{c.name}</td>
                <td className="px-3 py-2 text-ink-400">{c.workspace_name}</td>
                <td className="px-3 py-2 font-mono text-ink-500">{c.host}</td>
              </tr>
            ))}
          </SectionTable>
        )}
      </div>
      <div>
        <h3 className="mb-2 text-[11px] font-semibold uppercase tracking-widest text-ink-500">Disconnected agents</h3>
        {data && data.disconnected_agents.length === 0 && <p className="text-sm text-ink-400">None.</p>}
        {data && data.disconnected_agents.length > 0 && (
          <SectionTable headers={["Connection", "Workspace", "Last seen"]}>
            {data.disconnected_agents.map((a) => (
              <tr key={a.id}>
                <td className="px-3 py-2 text-ink-50">{a.connection_name}</td>
                <td className="px-3 py-2 text-ink-400">{a.workspace_name}</td>
                <td className="px-3 py-2 text-ink-500">{a.last_seen_at ? new Date(a.last_seen_at).toLocaleString() : "Never"}</td>
              </tr>
            ))}
          </SectionTable>
        )}
      </div>
    </div>
  );
}

function AlertsTab() {
  const { data } = useQuery({ queryKey: ["admin-alerts"], queryFn: () => adminApi.listAlerts({ limit: 100 }) });
  return (
    <SectionTable headers={["Workspace", "Type", "Severity", "Title", "Read", "Created"]}>
      {data?.items.map((a) => (
        <tr key={a.id}>
          <td className="px-3 py-2 text-ink-400">{a.workspace_name}</td>
          <td className="px-3 py-2 text-ink-400">{a.alert_type}</td>
          <td className="px-3 py-2 text-ink-400">{a.severity}</td>
          <td className="px-3 py-2 text-ink-50">{a.title}</td>
          <td className="px-3 py-2 text-ink-400">{a.is_read ? "Yes" : "No"}</td>
          <td className="px-3 py-2 text-ink-500">{new Date(a.created_at).toLocaleString()}</td>
        </tr>
      ))}
    </SectionTable>
  );
}

function ErrorsTab() {
  const { data } = useQuery({ queryKey: ["admin-error-logs"], queryFn: () => adminApi.listErrorLogs({ limit: 100 }) });
  return (
    <div className="flex flex-col gap-2">
      {data && data.items.length === 0 && <p className="text-sm text-ink-400">No captured errors.</p>}
      {data?.items.map((e) => (
        <Card key={e.id} className="p-3 text-xs">
          <div className="flex items-center justify-between">
            <span className="font-mono font-medium text-ink-50">
              {e.method} {e.path}
            </span>
            <span className="text-ink-500">{new Date(e.created_at).toLocaleString()}</span>
          </div>
          <p className="mt-1 text-red-400">{e.error_message}</p>
        </Card>
      ))}
    </div>
  );
}

function AuditLogTab() {
  const { data } = useQuery({ queryKey: ["admin-audit-logs"], queryFn: () => adminApi.listAuditLogs({ limit: 100 }) });
  return (
    <SectionTable headers={["Actor", "Workspace", "Action", "Target", "IP", "When"]}>
      {data?.items.map((log) => (
        <tr key={log.id}>
          <td className="px-3 py-2 text-ink-50">{log.actor_email ?? "system"}</td>
          <td className="px-3 py-2 text-ink-400">{log.workspace_name ?? "—"}</td>
          <td className="px-3 py-2 font-mono text-ink-400">{log.action}</td>
          <td className="px-3 py-2 text-ink-500">{log.target_type ? `${log.target_type}:${log.target_id}` : "—"}</td>
          <td className="px-3 py-2 text-ink-500">{log.ip_address ?? "—"}</td>
          <td className="px-3 py-2 text-ink-500">{new Date(log.created_at).toLocaleString()}</td>
        </tr>
      ))}
    </SectionTable>
  );
}

export function AdminPage() {
  const [tab, setTab] = useState<Tab>("Overview");
  const user = useAuthStore((s) => s.user);

  if (!user?.is_superadmin) {
    return (
      <DashboardLayout>
        <Card className="p-10 text-center">
          <p className="text-sm font-medium text-ink-100">You don't have access to this page.</p>
        </Card>
      </DashboardLayout>
    );
  }

  return (
    <DashboardLayout>
      <div className="flex flex-col gap-6">
        <PageHeader eyebrow="System" title="Admin" />

        <div className="flex flex-wrap gap-1 border-b border-ink-800 pb-2">
          {TABS.map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={clsx(
                "rounded-md px-3 py-1.5 text-sm font-medium transition-colors",
                tab === t ? "bg-brand-500/10 text-brand-300" : "text-ink-400 hover:bg-ink-800 hover:text-ink-100",
              )}
            >
              {t}
            </button>
          ))}
        </div>

        {tab === "Overview" && <OverviewTab />}
        {tab === "Users" && <UsersTab />}
        {tab === "Workspaces" && <WorkspacesTab />}
        {tab === "Revenue" && <RevenueTab />}
        {tab === "AI usage" && <AIUsageTab />}
        {tab === "Connections" && <ConnectionsTab />}
        {tab === "Agents" && <AgentsTab />}
        {tab === "Failed integrations" && <FailedIntegrationsTab />}
        {tab === "Alerts" && <AlertsTab />}
        {tab === "Errors" && <ErrorsTab />}
        {tab === "Audit log" && <AuditLogTab />}
      </div>
    </DashboardLayout>
  );
}
