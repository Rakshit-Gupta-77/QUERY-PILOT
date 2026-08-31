import { CheckCircle2 } from "lucide-react";
import { Badge } from "./ui/Badge";
import type { Finding } from "../lib/types";

const SEVERITY_TONE: Record<Finding["severity"], "red" | "amber" | "slate"> = {
  CRITICAL: "red",
  HIGH: "red",
  MEDIUM: "amber",
  LOW: "slate",
};

export function FindingsList({ findings }: { findings: Finding[] }) {
  if (findings.length === 0) {
    return (
      <div className="flex items-center gap-2 rounded-md border border-brand-500/25 bg-brand-500/[0.06] p-3 text-sm text-brand-300">
        <CheckCircle2 className="h-4 w-4 shrink-0" />
        No issues detected by the rule engine for this query.
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-2">
      {findings.map((finding) => (
        <div key={finding.rule_id} className="rounded-md border border-ink-700 bg-ink-900/50 p-3">
          <div className="flex items-center gap-2">
            <Badge tone={SEVERITY_TONE[finding.severity]}>{finding.severity}</Badge>
            <p className="text-sm font-medium text-ink-50">{finding.title}</p>
          </div>
          <p className="mt-1.5 text-sm text-ink-400">{finding.explanation}</p>
          <p className="mt-1 text-sm text-brand-400">→ {finding.recommendation}</p>
        </div>
      ))}
    </div>
  );
}
