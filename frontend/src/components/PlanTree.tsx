import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import { clsx } from "clsx";
import type { PlanNode } from "../lib/types";

const EXPENSIVE_MS = 50;

function PlanNodeView({ node, depth }: { node: PlanNode; depth: number }) {
  const [open, setOpen] = useState(depth < 2);
  const children = node.Plans ?? [];
  const time = node["Actual Total Time"];
  const rows = node["Actual Rows"] ?? node["Plan Rows"];
  const expensive = typeof time === "number" && time >= EXPENSIVE_MS;
  const isScan = node["Node Type"]?.includes("Seq Scan");

  return (
    <div style={{ marginLeft: depth === 0 ? 0 : 16 }}>
      <button
        className="flex w-full items-center gap-1.5 rounded px-1.5 py-1 text-left font-mono text-xs hover:bg-ink-800/60"
        onClick={() => setOpen((v) => !v)}
        disabled={children.length === 0}
      >
        {children.length > 0 ? (
          open ? (
            <ChevronDown className="h-3 w-3 shrink-0 text-ink-500" />
          ) : (
            <ChevronRight className="h-3 w-3 shrink-0 text-ink-500" />
          )
        ) : (
          <span className="w-3" />
        )}
        <span className={clsx("font-semibold", isScan ? "text-amber-400" : "text-ink-100")}>{node["Node Type"]}</span>
        {node["Relation Name"] && <span className="text-ink-500">on {node["Relation Name"]}</span>}
        {rows !== undefined && <span className="text-ink-600">· {Math.round(rows).toLocaleString()} rows</span>}
        {time !== undefined && (
          <span className={clsx(expensive ? "font-semibold text-red-400" : "text-ink-600")}>· {time.toFixed(2)}ms</span>
        )}
      </button>
      {open && children.map((child, i) => <PlanNodeView key={i} node={child} depth={depth + 1} />)}
    </div>
  );
}

export function PlanTree({ plan }: { plan: PlanNode }) {
  return (
    <div className="rounded-md border border-ink-700 bg-ink-950 p-2">
      <PlanNodeView node={plan} depth={0} />
    </div>
  );
}
