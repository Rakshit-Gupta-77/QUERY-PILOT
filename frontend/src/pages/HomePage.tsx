import { ArrowRight, Terminal } from "lucide-react";
import { Link } from "react-router-dom";
import { Button } from "../components/ui/Button";

export function HomePage() {
  return (
    <div className="relative min-h-screen overflow-hidden bg-ink-950">
      <div
        className="pointer-events-none absolute inset-x-0 top-0 h-[520px] opacity-40"
        style={{
          backgroundImage:
            "radial-gradient(600px 300px at 50% -10%, rgba(15,191,114,0.18), transparent 70%)",
        }}
      />
      <div
        className="pointer-events-none absolute inset-0 opacity-[0.03]"
        style={{
          backgroundImage:
            "linear-gradient(rgba(255,255,255,1) 1px, transparent 1px), linear-gradient(90deg, rgba(255,255,255,1) 1px, transparent 1px)",
          backgroundSize: "48px 48px",
        }}
      />

      <header className="relative z-10 mx-auto flex max-w-6xl items-center justify-between px-6 py-6">
        <div className="flex items-center gap-2">
          <span className="flex h-6 w-6 items-center justify-center rounded bg-brand-500 text-xs font-bold text-ink-950">Q</span>
          <span className="text-sm font-semibold tracking-tight text-ink-50">QueryPilot</span>
        </div>
        <Link to="/login" className="text-sm font-medium text-ink-300 hover:text-ink-50">
          Log in
        </Link>
      </header>

      <main className="relative z-10 mx-auto flex max-w-4xl flex-col items-center px-6 pb-24 pt-16 text-center sm:pt-24">
        <span className="inline-flex items-center gap-2 rounded-full border border-ink-700 bg-ink-900 px-3 py-1 text-xs font-medium text-ink-300">
          <span className="h-1.5 w-1.5 rounded-full bg-brand-400 pulse-dot" />
          AI-powered PostgreSQL performance engineer
        </span>

        <h1 className="mt-6 max-w-3xl text-4xl font-semibold leading-tight tracking-tight text-ink-50 sm:text-5xl">
          Find and fix database performance problems{" "}
          <span className="text-brand-400">before your users feel them.</span>
        </h1>

        <p className="mt-5 max-w-xl text-base text-ink-400">
          Connect PostgreSQL, get a real execution-plan analysis and AI-backed optimization
          recommendations — benchmarked, never guessed.
        </p>

        <div className="mt-9 flex flex-wrap items-center justify-center gap-3">
          <Link to="/signup">
            <Button className="px-6 py-3 text-sm">
              Start 14-Day Free Trial <ArrowRight className="h-4 w-4" />
            </Button>
          </Link>
          <Link to="/login">
            <Button variant="secondary" className="px-6 py-3 text-sm">
              Log in
            </Button>
          </Link>
        </div>

        <div className="mt-16 w-full max-w-2xl rounded-lg border border-ink-700 bg-ink-900/80 p-1 text-left shadow-2xl">
          <div className="flex items-center gap-1.5 border-b border-ink-800 px-3 py-2">
            <span className="h-2.5 w-2.5 rounded-full bg-ink-600" />
            <span className="h-2.5 w-2.5 rounded-full bg-ink-600" />
            <span className="h-2.5 w-2.5 rounded-full bg-ink-600" />
            <span className="ml-2 flex items-center gap-1.5 text-xs text-ink-500">
              <Terminal className="h-3 w-3" /> query_analyzer
            </span>
          </div>
          <div className="p-4 font-mono text-xs leading-relaxed text-ink-300">
            <p>
              <span className="text-ink-600">01</span> <span className="text-sky-400">SELECT</span> * <span className="text-sky-400">FROM</span> orders{" "}
              <span className="text-sky-400">WHERE</span> user_id = 5000;
            </p>
            <p className="mt-3 text-ink-500">
              ✦ Sequential scan detected on <span className="text-ink-200">orders</span> — missing index on{" "}
              <span className="text-ink-200">user_id</span>
            </p>
            <p className="mt-3 flex items-center gap-3">
              <span className="text-ink-500">842ms</span>
              <span className="text-ink-600">→</span>
              <span className="text-ink-100">74ms</span>
              <span className="font-semibold text-brand-400">91.2% faster</span>
            </p>
          </div>
        </div>
      </main>
    </div>
  );
}
