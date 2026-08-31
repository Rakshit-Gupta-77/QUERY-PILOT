import type { HTMLAttributes } from "react";
import { clsx } from "clsx";

export function Card({ className, ...props }: HTMLAttributes<HTMLDivElement>) {
  return (
    <div
      className={clsx("rounded-lg border border-ink-700 bg-ink-800/60 shadow-[0_1px_0_0_rgba(255,255,255,0.02)]", className)}
      {...props}
    />
  );
}
