import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Database, ShieldCheck } from "lucide-react";
import { Link } from "react-router-dom";
import { DashboardLayout } from "../components/DashboardLayout";
import { Card } from "../components/ui/Card";
import { PageHeader } from "../components/ui/PageHeader";
import { StatTile } from "../components/ui/StatTile";
import { databaseApi } from "../lib/databaseApi";
import { daysUntil, formatPrice } from "../lib/format";
import { workspaceApi } from "../lib/workspaceApi";

export function DashboardPage() {
  const { data: workspaces, isLoading, isError } = useQuery({
    queryKey: ["workspaces"],
    queryFn: workspaceApi.list,
  });

  const { data: databases } = useQuery({
    queryKey: ["databases", workspaces?.[0]?.id],
    queryFn: () => databaseApi.list(workspaces![0].id),
    enabled: Boolean(workspaces?.[0]),
  });

  if (isLoading) {
    return (
      <DashboardLayout>
        <p className="text-sm text-ink-400">◌ Loading your workspace...</p>
      </DashboardLayout>
    );
  }

  if (isError || !workspaces || workspaces.length === 0) {
    return (
      <DashboardLayout>
        <p className="text-sm text-red-400">Could not load your workspace. Try refreshing the page.</p>
      </DashboardLayout>
    );
  }

  const workspace = workspaces[0];
  const subscription = workspace.subscription;
  const remainingDays = daysUntil(subscription?.trial_ends_at ?? null);
  const passing = databases?.filter((d) => d.last_test_status === "SUCCESS").length ?? 0;

  return (
    <DashboardLayout>
      <div className="flex flex-col gap-8">
        <PageHeader
          eyebrow={`You are the ${workspace.role.toLowerCase()}`}
          title={workspace.name}
          description="Your database performance command center."
        />

        {subscription?.status === "TRIALING" && remainingDays !== null && (
          <Card className="flex items-center justify-between border-brand-500/25 bg-brand-500/[0.06] p-4">
            <div className="flex items-center gap-3">
              <ShieldCheck className="h-4 w-4 text-brand-400" />
              <div>
                <p className="text-sm font-medium text-ink-50">
                  {remainingDays > 0
                    ? `${remainingDays} day${remainingDays === 1 ? "" : "s"} left in your free trial`
                    : "Your free trial has ended"}
                </p>
                <p className="text-xs text-ink-400">
                  You're on the {subscription.plan.name} plan. Connect a database to start finding performance issues.
                </p>
              </div>
            </div>
            <Link to="/dashboard/billing" className="shrink-0 text-xs font-medium text-brand-400 hover:text-brand-300">
              Upgrade →
            </Link>
          </Card>
        )}

        {subscription && (
          <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-6">
            <StatTile label="Plan" value={subscription.plan.name} />
            <StatTile label="Databases" value={`${databases?.length ?? 0} / ${subscription.plan.database_limit}`} />
            <StatTile label="Analyses" value={subscription.plan.analysis_limit.toLocaleString()} />
            <StatTile label="AI optimizations" value={subscription.plan.ai_optimization_limit.toLocaleString()} />
            <StatTile label="History" value={`${subscription.plan.history_retention_days}d`} />
            <StatTile label="Team seats" value={subscription.plan.team_member_limit} />
          </div>
        )}

        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          <Card className="p-6">
            <p className="text-xs font-semibold uppercase tracking-wide text-ink-400">Connected databases</p>
            {databases && databases.length > 0 ? (
              <>
                <p className="mt-3 text-3xl font-semibold tracking-tight text-ink-50">
                  {databases.length}
                  <span className="ml-2 text-sm font-normal text-ink-400">database{databases.length === 1 ? "" : "s"}</span>
                </p>
                <p className="mt-1 text-sm text-brand-400">{passing} passing connection checks</p>
              </>
            ) : (
              <p className="mt-3 text-sm text-ink-400">No databases connected yet.</p>
            )}
            <Link
              to="/dashboard/databases"
              className="mt-4 inline-flex items-center gap-1.5 text-xs font-medium text-brand-400 hover:text-brand-300"
            >
              <Database className="h-3.5 w-3.5" /> Manage databases <ArrowRight className="h-3 w-3" />
            </Link>
          </Card>

          <Card className="p-6">
            <p className="text-xs font-semibold uppercase tracking-wide text-ink-400">Billing</p>
            <p className="mt-3 text-3xl font-semibold tracking-tight text-ink-50">
              {subscription ? formatPrice(subscription.plan.price_cents, subscription.plan.key) : "—"}
            </p>
            <p className="mt-1 text-sm text-ink-400">{subscription?.status ?? "—"}</p>
            <Link
              to="/dashboard/billing"
              className="mt-4 inline-flex items-center gap-1.5 text-xs font-medium text-brand-400 hover:text-brand-300"
            >
              Manage billing <ArrowRight className="h-3 w-3" />
            </Link>
          </Card>
        </div>
      </div>
    </DashboardLayout>
  );
}
