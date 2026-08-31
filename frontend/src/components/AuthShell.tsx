import { Link } from "react-router-dom";
import type { ReactNode } from "react";
import { Card } from "./ui/Card";

export function AuthShell({ title, subtitle, children }: { title: string; subtitle?: string; children: ReactNode }) {
  return (
    <div className="flex min-h-screen items-center justify-center bg-ink-950 px-4">
      <div className="w-full max-w-md">
        <Link to="/" className="mb-8 flex items-center justify-center gap-2">
          <span className="flex h-6 w-6 items-center justify-center rounded bg-brand-500 text-xs font-bold text-ink-950">Q</span>
          <span className="text-sm font-semibold tracking-tight text-ink-50">QueryPilot</span>
        </Link>
        <Card className="p-8">
          <h1 className="text-lg font-semibold tracking-tight text-ink-50">{title}</h1>
          {subtitle && <p className="mt-1 text-sm text-ink-400">{subtitle}</p>}
          {children}
        </Card>
      </div>
    </div>
  );
}
