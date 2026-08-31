import { useQuery, useQueryClient } from "@tanstack/react-query";
import { GitBranch } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { DashboardLayout } from "../components/DashboardLayout";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { PageHeader } from "../components/ui/PageHeader";
import { extractErrorMessage } from "../lib/apiClient";
import { githubApi } from "../lib/githubApi";
import type { FileReview, GitHubRepository } from "../lib/types";
import { workspaceApi } from "../lib/workspaceApi";

function FindingsList({ review }: { review: FileReview }) {
  return (
    <div className="rounded-md border border-ink-700 bg-ink-900/50 p-4">
      <p className="font-mono text-sm font-medium text-ink-100">{review.path}</p>
      <ul className="mt-2 space-y-1.5">
        {review.findings.map((f) => (
          <li key={f.statement_index} className="text-xs text-ink-400">
            <Badge tone="slate">{f.safety_class}</Badge>
            {f.select_star && (
              <span className="ml-2">
                <Badge tone="amber">SELECT *</Badge>
              </span>
            )}
            <code className="ml-2 text-ink-500">{f.snippet}</code>
          </li>
        ))}
      </ul>
      {review.ai_summary && (
        <div className="mt-3 border-t border-ink-800 pt-3">
          <p className="text-xs text-ink-300">{review.ai_summary}</p>
          {review.ai_suggestions.length > 0 && (
            <ul className="mt-1 list-inside list-disc text-xs text-ink-400">
              {review.ai_suggestions.map((s, i) => (
                <li key={i}>{s}</li>
              ))}
            </ul>
          )}
        </div>
      )}
    </div>
  );
}

function RepoRow({ workspaceId, repo, canManage }: { workspaceId: string; repo: GitHubRepository; canManage: boolean }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [reviews, setReviews] = useState<FileReview[] | null>(null);

  const [owner, name] = repo.full_name.split("/");

  const handleReview = async () => {
    setBusy(true);
    setError(null);
    try {
      const result = await githubApi.reviewRepository(workspaceId, owner, name);
      setReviews(result);
    } catch (e) {
      setError(extractErrorMessage(e, "Could not review this repository."));
    } finally {
      setBusy(false);
    }
  };

  return (
    <Card className="p-4">
      <div className="flex items-center justify-between">
        <div>
          <p className="font-mono text-sm font-medium text-ink-50">{repo.full_name}</p>
          <p className="text-xs text-ink-500">
            {repo.private ? "Private" : "Public"} · {repo.default_branch}
          </p>
        </div>
        {canManage && (
          <Button variant="secondary" onClick={handleReview} loading={busy}>
            Review SQL
          </Button>
        )}
      </div>
      {error && <p className="mt-2 text-sm text-red-400">{error}</p>}
      {reviews && reviews.length === 0 && <p className="mt-2 text-xs text-ink-500">No SQL/migration files found.</p>}
      {reviews && reviews.length > 0 && (
        <div className="mt-3 flex flex-col gap-3">
          {reviews.map((r) => (
            <FindingsList key={r.path} review={r} />
          ))}
        </div>
      )}
    </Card>
  );
}

export function GitHubPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [connectBusy, setConnectBusy] = useState(false);
  const [disconnectBusy, setDisconnectBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ kind: "success" | "error"; message?: string } | null>(null);

  const { data: workspaces } = useQuery({ queryKey: ["workspaces"], queryFn: workspaceApi.list });
  const workspace = workspaces?.[0];
  const canManage = workspace?.role === "OWNER" || workspace?.role === "ADMIN";

  const { data: connection, isLoading } = useQuery({
    queryKey: ["github-connection", workspace?.id],
    queryFn: () => githubApi.getConnection(workspace!.id),
    enabled: Boolean(workspace),
  });

  const { data: repositories } = useQuery({
    queryKey: ["github-repositories", workspace?.id],
    queryFn: () => githubApi.listRepositories(workspace!.id),
    enabled: Boolean(workspace) && Boolean(connection) && canManage,
  });

  useEffect(() => {
    const connected = searchParams.get("connected");
    if (connected === "success" || connected === "error") {
      setBanner({ kind: connected, message: searchParams.get("message") ?? undefined });
      searchParams.delete("connected");
      searchParams.delete("message");
      setSearchParams(searchParams, { replace: true });
      queryClient.invalidateQueries({ queryKey: ["github-connection", workspace?.id] });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleConnect = async () => {
    if (!workspace) return;
    setConnectBusy(true);
    setError(null);
    try {
      const { install_url } = await githubApi.getInstallUrl(workspace.id);
      window.location.href = install_url;
    } catch (e) {
      setError(extractErrorMessage(e, "Could not start the GitHub install flow."));
      setConnectBusy(false);
    }
  };

  const handleDisconnect = async () => {
    if (!workspace) return;
    setDisconnectBusy(true);
    setError(null);
    try {
      await githubApi.disconnect(workspace.id);
      queryClient.invalidateQueries({ queryKey: ["github-connection", workspace.id] });
    } catch (e) {
      setError(extractErrorMessage(e, "Could not disconnect GitHub."));
    } finally {
      setDisconnectBusy(false);
    }
  };

  return (
    <DashboardLayout>
      <div className="flex flex-col gap-6">
        <PageHeader eyebrow="Integrations" title="GitHub" />

        {banner?.kind === "success" && (
          <Card className="border-brand-500/30 bg-brand-500/[0.06] p-4 text-sm text-brand-300">GitHub connected.</Card>
        )}
        {banner?.kind === "error" && (
          <Card className="border-red-500/30 bg-red-500/[0.06] p-4 text-sm text-red-300">
            Could not connect GitHub{banner.message ? `: ${banner.message}` : "."}
          </Card>
        )}
        {error && <p className="text-sm text-red-400">{error}</p>}

        {isLoading && <p className="text-sm text-ink-400">◌ Loading...</p>}

        {!isLoading && !connection && (
          <EmptyState
            icon={GitBranch}
            title="Connect a GitHub repository"
            description="QueryPilot only reads the repositories you choose during install — it never pushes or modifies code."
            action={
              canManage ? (
                <Button onClick={handleConnect} loading={connectBusy}>
                  <GitBranch className="h-4 w-4" /> Connect GitHub
                </Button>
              ) : (
                <p className="text-xs text-ink-500">Ask a workspace admin to connect GitHub.</p>
              )
            }
          />
        )}

        {connection && (
          <>
            <Card className="flex items-center justify-between p-4">
              <div>
                <p className="text-sm font-medium text-ink-50">
                  Connected to {connection.account_login} ({connection.account_type})
                </p>
                <p className="text-xs text-ink-500">Installation #{connection.installation_id}</p>
              </div>
              {canManage && (
                <Button variant="danger" onClick={handleDisconnect} loading={disconnectBusy}>
                  Disconnect
                </Button>
              )}
            </Card>

            <div className="flex flex-col gap-3">
              {repositories?.map((repo) => (
                <RepoRow key={repo.id} workspaceId={workspace!.id} repo={repo} canManage={Boolean(canManage)} />
              ))}
              {repositories && repositories.length === 0 && (
                <p className="text-sm text-ink-400">No repositories are accessible to this installation.</p>
              )}
            </div>
          </>
        )}
      </div>
    </DashboardLayout>
  );
}
