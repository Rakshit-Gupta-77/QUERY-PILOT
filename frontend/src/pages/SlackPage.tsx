import { useQuery, useQueryClient } from "@tanstack/react-query";
import { MessageSquare } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DashboardLayout } from "../components/DashboardLayout";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { PageHeader } from "../components/ui/PageHeader";
import { extractErrorMessage } from "../lib/apiClient";
import { slackApi } from "../lib/slackApi";
import { workspaceApi } from "../lib/workspaceApi";

function ToggleRow({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex items-center justify-between py-2 text-sm text-ink-300">
      {label}
      <input type="checkbox" checked={checked} onChange={(e) => onChange(e.target.checked)} className="h-4 w-4 accent-brand-500" />
    </label>
  );
}

export function SlackPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [connectBusy, setConnectBusy] = useState(false);
  const [disconnectBusy, setDisconnectBusy] = useState(false);
  const [testBusy, setTestBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [testResult, setTestResult] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ kind: "success" | "error"; message?: string } | null>(null);

  const { data: workspaces } = useQuery({ queryKey: ["workspaces"], queryFn: workspaceApi.list });
  const workspace = workspaces?.[0];
  const canManage = workspace?.role === "OWNER" || workspace?.role === "ADMIN";

  const { data: connection, isLoading } = useQuery({
    queryKey: ["slack-connection", workspace?.id],
    queryFn: () => slackApi.getConnection(workspace!.id),
    enabled: Boolean(workspace),
  });

  const { data: channels } = useQuery({
    queryKey: ["slack-channels", workspace?.id],
    queryFn: () => slackApi.listChannels(workspace!.id),
    enabled: Boolean(workspace) && Boolean(connection) && canManage,
  });

  useEffect(() => {
    const connected = searchParams.get("connected");
    if (connected === "success" || connected === "error") {
      setBanner({ kind: connected, message: searchParams.get("message") ?? undefined });
      searchParams.delete("connected");
      searchParams.delete("message");
      setSearchParams(searchParams, { replace: true });
      queryClient.invalidateQueries({ queryKey: ["slack-connection", workspace?.id] });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["slack-connection", workspace?.id] });

  const handleConnect = async () => {
    if (!workspace) return;
    setConnectBusy(true);
    setError(null);
    try {
      const { authorize_url } = await slackApi.getAuthorizeUrl(workspace.id);
      window.location.href = authorize_url;
    } catch (e) {
      setError(extractErrorMessage(e, "Could not start the Slack connect flow."));
      setConnectBusy(false);
    }
  };

  const handleChannelChange = async (channelId: string) => {
    if (!workspace || !channels) return;
    const channel = channels.find((c) => c.id === channelId);
    if (!channel) return;
    setError(null);
    try {
      await slackApi.updatePreferences(workspace.id, { default_channel_id: channel.id, default_channel_name: channel.name });
      invalidate();
    } catch (e) {
      setError(extractErrorMessage(e, "Could not update the notification channel."));
    }
  };

  const handleToggle = async (field: string, value: boolean) => {
    if (!workspace) return;
    setError(null);
    try {
      await slackApi.updatePreferences(workspace.id, { [field]: value });
      invalidate();
    } catch (e) {
      setError(extractErrorMessage(e, "Could not update notification preferences."));
    }
  };

  const handleTest = async () => {
    if (!workspace) return;
    setTestBusy(true);
    setError(null);
    setTestResult(null);
    try {
      await slackApi.sendTestMessage(workspace.id);
      setTestResult("Test message sent.");
    } catch (e) {
      setError(extractErrorMessage(e, "Could not send a test message."));
    } finally {
      setTestBusy(false);
    }
  };

  const handleDisconnect = async () => {
    if (!workspace) return;
    setDisconnectBusy(true);
    setError(null);
    try {
      await slackApi.disconnect(workspace.id);
      invalidate();
    } catch (e) {
      setError(extractErrorMessage(e, "Could not disconnect Slack."));
    } finally {
      setDisconnectBusy(false);
    }
  };

  return (
    <DashboardLayout>
      <div className="flex flex-col gap-6">
        <PageHeader eyebrow="Integrations" title="Slack" />

        {banner?.kind === "success" && (
          <Card className="border-brand-500/30 bg-brand-500/[0.06] p-4 text-sm text-brand-300">Slack connected.</Card>
        )}
        {banner?.kind === "error" && (
          <Card className="border-red-500/30 bg-red-500/[0.06] p-4 text-sm text-red-300">
            Could not connect Slack{banner.message ? `: ${banner.message}` : "."}
          </Card>
        )}
        {error && <p className="text-sm text-red-400">{error}</p>}
        {testResult && <p className="text-sm text-brand-400">{testResult}</p>}

        {isLoading && <p className="text-sm text-ink-400">◌ Loading...</p>}

        {!isLoading && !connection && (
          <EmptyState
            icon={MessageSquare}
            title="Connect Slack to receive alerts in a channel"
            action={
              canManage ? (
                <Button onClick={handleConnect} loading={connectBusy}>
                  <MessageSquare className="h-4 w-4" /> Connect Slack
                </Button>
              ) : (
                <p className="text-xs text-ink-500">Ask a workspace admin to connect Slack.</p>
              )
            }
          />
        )}

        {connection && (
          <>
            <Card className="flex items-center justify-between p-4">
              <div>
                <p className="text-sm font-medium text-ink-50">Connected to {connection.team_name}</p>
                <p className="text-xs text-ink-500">
                  {connection.default_channel_name ? `Posting to #${connection.default_channel_name}` : "No channel selected yet"}
                </p>
              </div>
              {canManage && (
                <Button variant="danger" onClick={handleDisconnect} loading={disconnectBusy}>
                  Disconnect
                </Button>
              )}
            </Card>

            {canManage && (
              <Card className="flex flex-col gap-4 p-6">
                <div className="flex flex-col gap-1.5">
                  <label className="text-xs font-medium uppercase tracking-wide text-ink-300">Notification channel</label>
                  <select
                    className="rounded-md border border-ink-600 bg-ink-900 px-3 py-2 text-sm text-ink-50"
                    value={connection.default_channel_id ?? ""}
                    onChange={(e) => handleChannelChange(e.target.value)}
                  >
                    <option value="" disabled>
                      Select a channel
                    </option>
                    {channels?.map((c) => (
                      <option key={c.id} value={c.id}>
                        #{c.name}
                      </option>
                    ))}
                  </select>
                </div>

                <div className="divide-y divide-ink-800 border-t border-ink-800">
                  <ToggleRow
                    label="Performance regression alerts"
                    checked={connection.notify_regressions}
                    onChange={(v) => handleToggle("notify_regressions", v)}
                  />
                  <ToggleRow
                    label="Connection failure alerts"
                    checked={connection.notify_connection_failures}
                    onChange={(v) => handleToggle("notify_connection_failures", v)}
                  />
                  <ToggleRow
                    label="Billing/payment alerts"
                    checked={connection.notify_payment_failed}
                    onChange={(v) => handleToggle("notify_payment_failed", v)}
                  />
                </div>

                <Button variant="secondary" onClick={handleTest} loading={testBusy} disabled={!connection.default_channel_id}>
                  Send test message
                </Button>
              </Card>
            )}
          </>
        )}
      </div>
    </DashboardLayout>
  );
}
