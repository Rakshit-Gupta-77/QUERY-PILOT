import { useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Bell } from "lucide-react";
import { useState } from "react";
import { clsx } from "clsx";
import { DashboardLayout } from "../components/DashboardLayout";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { EmptyState } from "../components/ui/EmptyState";
import { PageHeader } from "../components/ui/PageHeader";
import { monitoringApi } from "../lib/monitoringApi";
import type { Alert } from "../lib/types";
import { workspaceApi } from "../lib/workspaceApi";

const SEVERITY_TONE: Record<string, "red" | "amber" | "slate"> = {
  CRITICAL: "red",
  HIGH: "red",
  MEDIUM: "amber",
  LOW: "slate",
};

function AlertRow({ alert, onMarkRead }: { alert: Alert; onMarkRead: (id: string) => void }) {
  return (
    <div className={clsx("rounded-lg border p-4", alert.is_read ? "border-ink-700 bg-ink-800/40" : "border-brand-500/30 bg-brand-500/[0.05]")}>
      <div className="flex items-start justify-between gap-4">
        <div className="flex items-start gap-3">
          <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0 text-ink-500" />
          <div>
            <div className="flex items-center gap-2">
              <Badge tone={SEVERITY_TONE[alert.severity] ?? "slate"}>{alert.severity}</Badge>
              <p className="text-sm font-medium text-ink-50">{alert.title}</p>
            </div>
            <p className="mt-1 text-sm text-ink-400">{alert.message}</p>
            <p className="mt-1 text-xs text-ink-600">{new Date(alert.created_at).toLocaleString()}</p>
          </div>
        </div>
        {!alert.is_read && (
          <Button variant="ghost" onClick={() => onMarkRead(alert.id)}>
            Mark read
          </Button>
        )}
      </div>
    </div>
  );
}

export function AlertsPage() {
  const queryClient = useQueryClient();
  const [unreadOnly, setUnreadOnly] = useState(false);

  const { data: workspaces } = useQuery({ queryKey: ["workspaces"], queryFn: workspaceApi.list });
  const workspace = workspaces?.[0];

  const { data: alerts, isLoading } = useQuery({
    queryKey: ["alerts", workspace?.id, unreadOnly],
    queryFn: () => monitoringApi.listAlerts(workspace!.id, unreadOnly),
    enabled: Boolean(workspace),
  });

  const handleMarkRead = async (alertId: string) => {
    if (!workspace) return;
    await monitoringApi.markAlertRead(workspace.id, alertId);
    queryClient.invalidateQueries({ queryKey: ["alerts", workspace.id] });
  };

  return (
    <DashboardLayout>
      <div className="flex flex-col gap-6">
        <PageHeader
          eyebrow="Monitoring"
          title="Alerts"
          actions={
            <label className="flex items-center gap-2 text-sm text-ink-400">
              <input type="checkbox" checked={unreadOnly} onChange={(e) => setUnreadOnly(e.target.checked)} />
              Unread only
            </label>
          }
        />

        {isLoading && <p className="text-sm text-ink-400">◌ Loading alerts...</p>}

        {alerts && alerts.length === 0 && (
          <EmptyState
            icon={Bell}
            title="No alerts"
            description="You'll see performance regressions and connection failures here as QueryPilot detects them."
          />
        )}

        {alerts && alerts.length > 0 && (
          <div className="flex flex-col gap-3">
            {alerts.map((alert) => (
              <AlertRow key={alert.id} alert={alert} onMarkRead={handleMarkRead} />
            ))}
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
