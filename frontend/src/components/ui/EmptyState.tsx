import type { LucideIcon } from "lucide-react";
import type { ReactNode } from "react";
import { Card } from "./Card";

export function EmptyState({
  icon: Icon,
  title,
  description,
  action,
}: {
  icon: LucideIcon;
  title: string;
  description?: string;
  action?: ReactNode;
}) {
  return (
    <Card className="flex flex-col items-center justify-center gap-3 border-dashed p-12 text-center">
      <div className="rounded-full border border-ink-600 bg-ink-900 p-3">
        <Icon className="h-5 w-5 text-ink-400" />
      </div>
      <p className="text-sm font-semibold uppercase tracking-wide text-ink-100">{title}</p>
      {description && <p className="max-w-sm text-sm text-ink-400">{description}</p>}
      {action}
    </Card>
  );
}
