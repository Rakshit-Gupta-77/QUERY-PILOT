import { clsx } from "clsx";
import type { HealthScore } from "../lib/types";

const CATEGORY_LABELS: Record<string, string> = {
  query_performance: "Query Performance",
  index_efficiency: "Index Efficiency",
  resource_usage: "Resource Usage",
  plan_stability: "Plan Stability",
  query_reliability: "Query Reliability",
};

function scoreColor(score: number): string {
  if (score >= 85) return "text-brand-400";
  if (score >= 60) return "text-amber-400";
  return "text-red-400";
}

export function HealthScoreCard({ health }: { health: HealthScore }) {
  return (
    <div className="rounded-md border border-ink-700 bg-ink-900/60 p-4">
      <div className="flex items-baseline gap-2">
        <span className={clsx("text-3xl font-semibold tabular-nums tracking-tight", scoreColor(health.overall))}>
          {health.overall}
        </span>
        <span className="text-sm text-ink-500">/ 100 database health</span>
      </div>
      <dl className="mt-4 grid grid-cols-1 gap-3 sm:grid-cols-2">
        {Object.entries(health.categories).map(([key, cat]) => (
          <div key={key} className="rounded border border-ink-700 p-2">
            <div className="flex items-center justify-between">
              <dt className="text-xs font-medium text-ink-300">{CATEGORY_LABELS[key] ?? key}</dt>
              <dd className={clsx("text-sm font-semibold tabular-nums", scoreColor(cat.score))}>{cat.score}</dd>
            </div>
            <p className="mt-1 text-xs text-ink-500">{cat.explanation}</p>
          </div>
        ))}
      </dl>
    </div>
  );
}
