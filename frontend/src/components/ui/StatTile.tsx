import type { LucideIcon } from "lucide-react";
import { clsx } from "clsx";
import { Card } from "./Card";

export function StatTile({
  label,
  value,
  icon: Icon,
  tone = "default",
}: {
  label: string;
  value: string | number;
  icon?: LucideIcon;
  tone?: "default" | "green" | "red";
}) {
  return (
    <Card className="flex items-start justify-between p-4">
      <div>
        <p className="text-xs font-medium uppercase tracking-wide text-ink-400">{label}</p>
        <p
          className={clsx(
            "mt-2 text-2xl font-semibold tabular-nums tracking-tight",
            tone === "green" && "text-brand-400",
            tone === "red" && "text-red-400",
            tone === "default" && "text-ink-50",
          )}
        >
          {value}
        </p>
      </div>
      {Icon && <Icon className="h-4 w-4 text-ink-500" />}
    </Card>
  );
}
