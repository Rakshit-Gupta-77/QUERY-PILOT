import type { ReactNode } from "react";
import { clsx } from "clsx";

type Tone = "green" | "red" | "amber" | "slate" | "blue";

const TONE_STYLES: Record<Tone, string> = {
  green: "bg-brand-500/10 text-brand-300 ring-1 ring-inset ring-brand-500/30",
  red: "bg-red-500/10 text-red-300 ring-1 ring-inset ring-red-500/30",
  amber: "bg-amber-500/10 text-amber-300 ring-1 ring-inset ring-amber-500/30",
  slate: "bg-ink-700 text-ink-300 ring-1 ring-inset ring-ink-600",
  blue: "bg-sky-500/10 text-sky-300 ring-1 ring-inset ring-sky-500/30",
};

export function Badge({ tone = "slate", dot, children }: { tone?: Tone; dot?: boolean; children: ReactNode }) {
  return (
    <span
      className={clsx(
        "inline-flex items-center gap-1.5 rounded px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide",
        TONE_STYLES[tone],
      )}
    >
      {dot && <span className={clsx("h-1.5 w-1.5 rounded-full", tone === "green" ? "bg-brand-400 pulse-dot" : "bg-current")} />}
      {children}
    </span>
  );
}
