import { type ButtonHTMLAttributes, forwardRef } from "react";
import { clsx } from "clsx";

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: "primary" | "secondary" | "ghost" | "danger";
  loading?: boolean;
}

export const Button = forwardRef<HTMLButtonElement, ButtonProps>(
  ({ className, variant = "primary", loading, disabled, children, ...props }, ref) => {
    return (
      <button
        ref={ref}
        disabled={disabled || loading}
        className={clsx(
          "inline-flex items-center justify-center gap-2 rounded-md px-4 py-2 text-sm font-medium tracking-tight transition-all duration-150 focus:outline-none focus-visible:ring-2 focus-visible:ring-brand-400 focus-visible:ring-offset-2 focus-visible:ring-offset-ink-950 disabled:cursor-not-allowed disabled:opacity-40",
          variant === "primary" &&
            "bg-brand-500 text-ink-950 hover:bg-brand-400 active:bg-brand-600 shadow-[0_0_0_1px_rgba(15,191,114,0.4)]",
          variant === "secondary" &&
            "border border-ink-600 bg-ink-800 text-ink-50 hover:border-ink-500 hover:bg-ink-700",
          variant === "ghost" && "text-ink-300 hover:bg-ink-800 hover:text-ink-50",
          variant === "danger" && "bg-red-500/90 text-white hover:bg-red-500",
          className,
        )}
        {...props}
      >
        {loading ? (
          <span className="inline-flex items-center gap-1.5">
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current" />
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current [animation-delay:150ms]" />
            <span className="h-1.5 w-1.5 animate-pulse rounded-full bg-current [animation-delay:300ms]" />
          </span>
        ) : (
          children
        )}
      </button>
    );
  },
);
Button.displayName = "Button";
