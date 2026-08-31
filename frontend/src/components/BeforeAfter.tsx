import { ArrowDown } from "lucide-react";
import type { Benchmark } from "../lib/types";

function formatMs(ms: number | null): string {
  if (ms === null) return "—";
  if (ms >= 1000) return `${(ms / 1000).toFixed(2)}s`;
  return `${ms.toFixed(1)}ms`;
}

export function BeforeAfter({ benchmark }: { benchmark: Benchmark }) {
  const improved = benchmark.improvement_pct !== null && benchmark.improvement_pct > 0;
  return (
    <div className="rounded-lg border border-ink-700 bg-ink-950 p-6">
      <div className="grid grid-cols-3 items-center gap-4 text-center">
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">Before</p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-ink-300">
            {formatMs(benchmark.before_execution_time_ms)}
          </p>
        </div>
        <div className="flex flex-col items-center text-ink-600">
          <ArrowDown className={improved ? "h-5 w-5 text-brand-400" : "h-5 w-5"} />
        </div>
        <div>
          <p className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">After</p>
          <p className="mt-2 font-mono text-2xl font-semibold tabular-nums text-ink-50">
            {formatMs(benchmark.after_execution_time_ms)}
          </p>
        </div>
      </div>
      <div className="mt-5 border-t border-ink-800 pt-4 text-center">
        <p className={improved ? "text-3xl font-bold tracking-tight text-brand-400" : "text-2xl font-semibold text-ink-400"}>
          {benchmark.improvement_pct === null ? "—" : `${benchmark.improvement_pct.toFixed(1)}% FASTER`}
        </p>
      </div>
      {benchmark.rollback_sql && (
        <p className="mt-4 text-center text-xs text-ink-500">
          Rollback available: <code className="rounded bg-ink-800 px-1.5 py-0.5 font-mono text-ink-300">{benchmark.rollback_sql}</code>
        </p>
      )}
    </div>
  );
}
