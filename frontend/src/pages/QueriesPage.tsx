import { useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Terminal } from "lucide-react";
import { useState } from "react";
import { DashboardLayout } from "../components/DashboardLayout";
import { FindingsList } from "../components/FindingsList";
import { PlanTree } from "../components/PlanTree";
import { RecommendationPanel } from "../components/RecommendationPanel";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { PageHeader } from "../components/ui/PageHeader";
import { agentApi } from "../lib/agentApi";
import { extractErrorMessage } from "../lib/apiClient";
import { databaseApi } from "../lib/databaseApi";
import { optimizationApi } from "../lib/optimizationApi";
import { queryIntelligenceApi } from "../lib/queryIntelligenceApi";
import type { QueryAnalysis, Recommendation, WorkspaceRole } from "../lib/types";
import { workspaceApi } from "../lib/workspaceApi";

function SqlEditor({ value, onChange }: { value: string; onChange: (v: string) => void }) {
  const lines = value.split("\n").length;
  return (
    <div className="mt-3 flex overflow-hidden rounded-md border border-ink-700 bg-ink-950">
      <div className="select-none border-r border-ink-800 bg-ink-900/60 px-3 py-3 text-right font-mono text-xs leading-6 text-ink-600">
        {Array.from({ length: lines }, (_, i) => (
          <div key={i}>{i + 1}</div>
        ))}
      </div>
      <textarea
        className="h-32 flex-1 resize-none bg-transparent p-3 font-mono text-sm leading-6 text-ink-100 outline-none placeholder:text-ink-600"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        spellCheck={false}
      />
    </div>
  );
}

interface AnalysisResultProps {
  analysis: QueryAnalysis;
  workspaceId: string;
  connectionId: string;
  workspaceRole: WorkspaceRole;
}

function AnalysisResult({ analysis, workspaceId, connectionId, workspaceRole }: AnalysisResultProps) {
  const [recommendation, setRecommendation] = useState<Recommendation | null>(null);
  const [generating, setGenerating] = useState(false);
  const [aiError, setAiError] = useState<string | null>(null);

  const handleGetRecommendation = async () => {
    setGenerating(true);
    setAiError(null);
    try {
      const rec = await optimizationApi.generate(workspaceId, connectionId, analysis.id);
      setRecommendation(rec);
    } catch (e) {
      setAiError(extractErrorMessage(e, "Could not get an AI recommendation."));
    } finally {
      setGenerating(false);
    }
  };

  return (
    <div className="mt-5 flex flex-col gap-5 border-t border-ink-800 pt-5">
      <div className="flex flex-wrap items-center gap-2 text-xs text-ink-500">
        <Badge tone="slate">{analysis.safety_class}</Badge>
        <span>{analysis.executed ? "◌ Executed with EXPLAIN ANALYZE" : "Plan estimate only (not executed)"}</span>
        {analysis.planning_time_ms !== null && <span>Planning: {analysis.planning_time_ms.toFixed(2)}ms</span>}
        {analysis.execution_time_ms !== null && <span>Execution: {analysis.execution_time_ms.toFixed(2)}ms</span>}
      </div>
      <div>
        <p className="mb-2 text-[11px] font-semibold uppercase tracking-widest text-ink-500">Problems &amp; recommendations</p>
        <FindingsList findings={analysis.findings_json} />
      </div>
      <div>
        <p className="mb-2 text-[11px] font-semibold uppercase tracking-widest text-ink-500">Execution plan</p>
        <PlanTree plan={analysis.plan_json} />
      </div>
      <div>
        {!recommendation && (
          <Button variant="secondary" loading={generating} onClick={handleGetRecommendation}>
            Ask QueryPilot AI for a recommendation
          </Button>
        )}
        {aiError && <p className="mt-2 text-sm text-red-400">{aiError}</p>}
        {recommendation && (
          <RecommendationPanel
            workspaceId={workspaceId}
            connectionId={connectionId}
            analysisId={analysis.id}
            recommendation={recommendation}
            workspaceRole={workspaceRole}
          />
        )}
      </div>
    </div>
  );
}

export function QueriesPage() {
  const queryClient = useQueryClient();
  const [sql, setSql] = useState("SELECT * FROM ");
  const [result, setResult] = useState<QueryAnalysis | null>(null);
  const [analyzing, setAnalyzing] = useState(false);
  const [collecting, setCollecting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusNote, setStatusNote] = useState<string | null>(null);

  const { data: workspaces } = useQuery({ queryKey: ["workspaces"], queryFn: workspaceApi.list });
  const workspace = workspaces?.[0];

  const { data: connections } = useQuery({
    queryKey: ["databases", workspace?.id],
    queryFn: () => databaseApi.list(workspace!.id),
    enabled: Boolean(workspace),
  });
  const [connectionId, setConnectionId] = useState<string | null>(null);
  const activeConnectionId = connectionId ?? connections?.[0]?.id ?? null;
  const activeConnection = connections?.find((c) => c.id === activeConnectionId);
  const isAgentConnection = activeConnection?.connection_mode === "AGENT";

  const { data: history } = useQuery({
    queryKey: ["query-analyses", activeConnectionId],
    queryFn: () => queryIntelligenceApi.listAnalyses(workspace!.id, activeConnectionId!),
    enabled: Boolean(workspace && activeConnectionId),
  });

  const { data: stats, refetch: refetchStats } = useQuery({
    queryKey: ["query-stats", activeConnectionId],
    queryFn: () => queryIntelligenceApi.listStats(workspace!.id, activeConnectionId!),
    enabled: Boolean(workspace && activeConnectionId) && !isAgentConnection,
  });

  const pollAgentAnalysis = async (commandId: string) => {
    if (!workspace || !activeConnectionId) return;
    for (let attempt = 0; attempt < 30; attempt++) {
      await new Promise((resolve) => setTimeout(resolve, 2000));
      const status = await agentApi.getAnalyzeStatus(workspace.id, activeConnectionId, commandId);
      if (status.status === "COMPLETED") {
        const analyses = await queryIntelligenceApi.listAnalyses(workspace.id, activeConnectionId);
        setResult(analyses[0] ?? null);
        setStatusNote(null);
        queryClient.invalidateQueries({ queryKey: ["query-analyses", activeConnectionId] });
        return;
      }
      if (status.status === "FAILED") {
        setError(status.error ?? "The agent could not analyze this query.");
        setStatusNote(null);
        return;
      }
      setStatusNote(`◌ Waiting for the private agent... (${attempt + 1})`);
    }
    setError("Timed out waiting for the private agent to respond.");
    setStatusNote(null);
  };

  const handleAnalyze = async () => {
    if (!workspace || !activeConnectionId) return;
    setAnalyzing(true);
    setError(null);
    setStatusNote(null);
    try {
      if (isAgentConnection) {
        setStatusNote("◌ Sending query to the private agent...");
        const command = await agentApi.enqueueAnalyze(workspace.id, activeConnectionId, sql);
        await pollAgentAnalysis(command.id);
      } else {
        const analysis = await queryIntelligenceApi.analyze(workspace.id, activeConnectionId, sql);
        setResult(analysis);
        queryClient.invalidateQueries({ queryKey: ["query-analyses", activeConnectionId] });
      }
    } catch (e) {
      setError(extractErrorMessage(e, "Could not analyze this query."));
    } finally {
      setAnalyzing(false);
    }
  };

  const handleCollect = async () => {
    if (!workspace || !activeConnectionId) return;
    setCollecting(true);
    setError(null);
    try {
      await queryIntelligenceApi.collectStats(workspace.id, activeConnectionId);
      await refetchStats();
    } catch (e) {
      setError(extractErrorMessage(e, "Could not collect query statistics."));
    } finally {
      setCollecting(false);
    }
  };

  if (connections && connections.length === 0) {
    return (
      <DashboardLayout>
        <PageHeader eyebrow="Analysis" title="Query analyzer" />
        <div className="mt-6">
          <EmptyState
            icon={Terminal}
            title="No databases connected"
            description="Connect a database first to analyze queries."
          />
        </div>
      </DashboardLayout>
    );
  }

  return (
    <DashboardLayout>
      <div className="flex flex-col gap-6">
        <PageHeader
          eyebrow="Analysis"
          title="Query analyzer"
          description="Real execution plans, deterministic findings, and AI-backed recommendations."
          actions={
            connections && connections.length > 1 ? (
              <select
                className="rounded-md border border-ink-600 bg-ink-900 px-3 py-1.5 text-sm text-ink-50"
                value={activeConnectionId ?? ""}
                onChange={(e) => setConnectionId(e.target.value)}
              >
                {connections.map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
              </select>
            ) : undefined
          }
        />

        <Card className="p-6">
          <div className="flex items-center gap-2">
            <Terminal className="h-3.5 w-3.5 text-ink-500" />
            <h2 className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">SQL Query</h2>
          </div>
          <SqlEditor value={sql} onChange={setSql} />
          <div className="mt-3 flex items-center gap-3">
            <Button onClick={handleAnalyze} loading={analyzing} disabled={!activeConnectionId}>
              <Play className="h-3.5 w-3.5" /> Analyze query
            </Button>
            {statusNote && <p className="text-xs text-ink-400">{statusNote}</p>}
            {error && <p className="text-sm text-red-400">{error}</p>}
          </div>
          {result && workspace && activeConnectionId && (
            <AnalysisResult
              analysis={result}
              workspaceId={workspace.id}
              connectionId={activeConnectionId}
              workspaceRole={workspace.role}
            />
          )}
        </Card>

        {!isAgentConnection && (
          <Card className="p-6">
            <div className="flex items-center justify-between">
              <h2 className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">Slow queries</h2>
              <Button variant="secondary" onClick={handleCollect} loading={collecting} disabled={!activeConnectionId}>
                Collect stats
              </Button>
            </div>
            {stats && stats.length === 0 && (
              <p className="mt-3 text-sm text-ink-400">
                No query statistics yet. Click "Collect stats" (requires pg_stat_statements on the connected database).
              </p>
            )}
            {stats && stats.length > 0 && (
              <table className="mt-4 w-full text-left text-xs">
                <thead>
                  <tr className="text-ink-500">
                    <th className="pb-1 pr-4 font-medium">Query</th>
                    <th className="pb-1 pr-4 font-medium">Calls</th>
                    <th className="pb-1 pr-4 font-medium">Mean (ms)</th>
                    <th className="pb-1 font-medium">Total (ms)</th>
                  </tr>
                </thead>
                <tbody>
                  {stats.map((stat) => (
                    <tr key={stat.fingerprint_hash} className="border-t border-ink-800">
                      <td className="max-w-md truncate py-1.5 pr-4 font-mono text-ink-300" title={stat.fingerprint_text}>
                        {stat.fingerprint_text}
                      </td>
                      <td className="py-1.5 pr-4 text-ink-400">{stat.calls.toLocaleString()}</td>
                      <td className="py-1.5 pr-4 text-ink-400">{stat.mean_exec_time_ms.toFixed(2)}</td>
                      <td className="py-1.5 font-medium text-ink-50">{stat.total_exec_time_ms.toFixed(2)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </Card>
        )}

        {history && history.length > 0 && (
          <Card className="p-6">
            <h2 className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">History</h2>
            <div className="mt-3 flex flex-col gap-2">
              {history.map((analysis) => (
                <button
                  key={analysis.id}
                  className="rounded-md border border-ink-700 p-2 text-left text-xs hover:bg-ink-800/50"
                  onClick={() => setResult(analysis)}
                >
                  <span className="font-mono text-ink-300">{analysis.fingerprint_text.slice(0, 100)}</span>
                  <span className="ml-2 text-ink-600">
                    {analysis.findings_json.length} finding{analysis.findings_json.length === 1 ? "" : "s"} ·{" "}
                    {new Date(analysis.created_at).toLocaleString()}
                  </span>
                </button>
              ))}
            </div>
          </Card>
        )}
      </div>
    </DashboardLayout>
  );
}
