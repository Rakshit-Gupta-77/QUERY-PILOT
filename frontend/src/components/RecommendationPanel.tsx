import { Sparkles } from "lucide-react";
import { useState } from "react";
import { BeforeAfter } from "./BeforeAfter";
import { Button } from "./ui/Button";
import { extractErrorMessage } from "../lib/apiClient";
import { optimizationApi } from "../lib/optimizationApi";
import type { Benchmark, Recommendation, WorkspaceRole } from "../lib/types";

interface Props {
  workspaceId: string;
  connectionId: string;
  analysisId: string;
  recommendation: Recommendation;
  workspaceRole: WorkspaceRole;
}

export function RecommendationPanel({ workspaceId, connectionId, analysisId, recommendation, workspaceRole }: Props) {
  const canApplyIndex = workspaceRole === "OWNER" || workspaceRole === "ADMIN";
  const [rewriteBenchmark, setRewriteBenchmark] = useState<Benchmark | null>(null);
  const [indexBenchmarks, setIndexBenchmarks] = useState<Record<string, Benchmark>>({});
  const [approvals, setApprovals] = useState<Record<string, boolean>>({});
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const handleBenchmarkRewrite = async () => {
    if (!recommendation.optimized_sql) return;
    setBusy("rewrite");
    setError(null);
    try {
      const result = await optimizationApi.benchmarkRewrite(
        workspaceId,
        connectionId,
        analysisId,
        recommendation.id,
        recommendation.optimized_sql,
      );
      setRewriteBenchmark(result);
    } catch (e) {
      setError(extractErrorMessage(e, "Could not benchmark this rewrite."));
    } finally {
      setBusy(null);
    }
  };

  const handleApplyIndex = async (createIndexSql: string) => {
    setBusy(createIndexSql);
    setError(null);
    try {
      const result = await optimizationApi.applyIndex(
        workspaceId,
        connectionId,
        analysisId,
        recommendation.id,
        createIndexSql,
        approvals[createIndexSql] ?? false,
      );
      setIndexBenchmarks((prev) => ({ ...prev, [createIndexSql]: result }));
    } catch (e) {
      setError(extractErrorMessage(e, "Could not apply this index."));
    } finally {
      setBusy(null);
    }
  };

  return (
    <div className="flex flex-col gap-5 rounded-lg border border-brand-500/25 bg-gradient-to-b from-brand-500/[0.06] to-transparent p-5">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Sparkles className="h-4 w-4 text-brand-400" />
          <h4 className="text-xs font-semibold uppercase tracking-widest text-brand-300">Optimization found</h4>
        </div>
        <span className="text-xs text-ink-500">
          {recommendation.model} · {(recommendation.confidence * 100).toFixed(0)}% confidence · $
          {recommendation.estimated_cost_usd.toFixed(4)}
        </span>
      </div>

      <p className="text-sm leading-relaxed text-ink-100">{recommendation.summary}</p>

      {recommendation.root_causes.length > 0 && (
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">Why</p>
          <ul className="mt-1.5 list-inside list-disc text-sm text-ink-300">
            {recommendation.root_causes.map((cause, i) => (
              <li key={i}>{cause}</li>
            ))}
          </ul>
        </div>
      )}

      {recommendation.recommendations.length > 0 && (
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">Recommended</p>
          <ul className="mt-1.5 list-inside list-disc text-sm text-ink-300">
            {recommendation.recommendations.map((rec, i) => (
              <li key={i}>{rec}</li>
            ))}
          </ul>
        </div>
      )}

      {recommendation.optimized_sql && (
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">Optimized query</p>
          <pre className="mt-1.5 overflow-x-auto rounded-md border border-ink-700 bg-ink-950 p-3 font-mono text-xs text-ink-100">
            {recommendation.optimized_sql}
          </pre>
          <Button variant="secondary" className="mt-2" loading={busy === "rewrite"} onClick={handleBenchmarkRewrite}>
            Benchmark this rewrite
          </Button>
          {rewriteBenchmark && (
            <div className="mt-3">
              <BeforeAfter benchmark={rewriteBenchmark} />
            </div>
          )}
        </div>
      )}

      {recommendation.index_recommendations.length > 0 && (
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">Index recommendations</p>
          <div className="mt-1.5 flex flex-col gap-3">
            {recommendation.index_recommendations.map((idx) => {
              const benchmark = indexBenchmarks[idx.create_index_sql];
              return (
                <div key={idx.create_index_sql} className="rounded-md border border-ink-700 bg-ink-900/50 p-3">
                  <pre className="overflow-x-auto rounded bg-ink-950 p-2 font-mono text-xs text-ink-100">
                    {idx.create_index_sql}
                  </pre>
                  <p className="mt-1.5 text-xs text-ink-500">{idx.rationale}</p>
                  {canApplyIndex ? (
                    !benchmark && (
                      <div className="mt-2 flex flex-wrap items-center gap-2">
                        <label className="flex items-center gap-1.5 text-xs text-ink-400">
                          <input
                            type="checkbox"
                            checked={approvals[idx.create_index_sql] ?? false}
                            onChange={(e) =>
                              setApprovals((prev) => ({ ...prev, [idx.create_index_sql]: e.target.checked }))
                            }
                          />
                          I approve creating this index on the connected database
                        </label>
                        <Button
                          variant="danger"
                          loading={busy === idx.create_index_sql}
                          disabled={!approvals[idx.create_index_sql]}
                          onClick={() => handleApplyIndex(idx.create_index_sql)}
                        >
                          Apply index
                        </Button>
                      </div>
                    )
                  ) : (
                    <p className="mt-2 text-xs text-ink-500">Only workspace admins can apply schema changes.</p>
                  )}
                  {benchmark && (
                    <div className="mt-3">
                      <BeforeAfter benchmark={benchmark} />
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        </div>
      )}

      {(recommendation.tradeoffs.length > 0 || recommendation.risks.length > 0) && (
        <div className="grid grid-cols-1 gap-4 border-t border-ink-800 pt-4 text-xs text-ink-400 sm:grid-cols-2">
          {recommendation.tradeoffs.length > 0 && (
            <div>
              <p className="font-semibold uppercase tracking-widest text-ink-500">Tradeoffs</p>
              <ul className="mt-1 list-inside list-disc">
                {recommendation.tradeoffs.map((t, i) => (
                  <li key={i}>{t}</li>
                ))}
              </ul>
            </div>
          )}
          {recommendation.risks.length > 0 && (
            <div>
              <p className="font-semibold uppercase tracking-widest text-ink-500">Risks</p>
              <ul className="mt-1 list-inside list-disc">
                {recommendation.risks.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
            </div>
          )}
        </div>
      )}

      {error && <p className="text-sm text-red-400">{error}</p>}
    </div>
  );
}
