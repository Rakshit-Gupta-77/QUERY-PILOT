import { useQuery, useQueryClient } from "@tanstack/react-query";
import { CheckCircle2, CreditCard } from "lucide-react";
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router-dom";
import { clsx } from "clsx";
import { DashboardLayout } from "../components/DashboardLayout";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { PageHeader } from "../components/ui/PageHeader";
import { billingApi } from "../lib/billingApi";
import { daysUntil, formatPrice } from "../lib/format";
import { extractErrorMessage } from "../lib/apiClient";
import type { Plan } from "../lib/types";
import { workspaceApi } from "../lib/workspaceApi";

function statusTone(status: string): "green" | "amber" | "red" {
  if (status === "ACTIVE" || status === "TRIALING") return "green";
  if (status === "PAST_DUE") return "amber";
  return "red";
}

function UsageBar({ label, used, limit }: { label: string; used: number; limit: number }) {
  const pct = limit > 0 ? Math.min(100, (used / limit) * 100) : 0;
  const atLimit = used >= limit;
  return (
    <div>
      <div className="flex items-center justify-between text-xs text-ink-400">
        <span>{label}</span>
        <span className={clsx("tabular-nums", atLimit && "font-semibold text-red-400")}>
          {used.toLocaleString()} / {limit.toLocaleString()}
        </span>
      </div>
      <div className="mt-1.5 h-1.5 rounded-full bg-ink-800">
        <div className={clsx("h-1.5 rounded-full", atLimit ? "bg-red-500" : "bg-brand-500")} style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}

function PlanCard({
  plan,
  isCurrent,
  canManage,
  billingConfigured,
  hasStripeCustomer,
  onChoose,
  busy,
}: {
  plan: Plan;
  isCurrent: boolean;
  canManage: boolean;
  billingConfigured: boolean;
  hasStripeCustomer: boolean;
  onChoose: (planKey: string) => void;
  busy: boolean;
}) {
  const unavailable = plan.key === "trial" || plan.key === "enterprise" || !plan.stripe_price_id;

  return (
    <Card
      className={clsx("flex flex-col gap-3 p-5", isCurrent && "border-brand-500/50 ring-1 ring-brand-500/30")}
      data-testid={`plan-card-${plan.key}`}
    >
      <div className="flex items-center justify-between">
        <h3 className="text-base font-semibold text-ink-50">{plan.name}</h3>
        {isCurrent && <CheckCircle2 className="h-4 w-4 text-brand-400" />}
      </div>
      <p className="text-2xl font-bold tracking-tight text-ink-50">{formatPrice(plan.price_cents, plan.key)}</p>
      <ul className="flex-1 space-y-1 text-xs text-ink-400">
        <li>{plan.database_limit.toLocaleString()} database connections</li>
        <li>{plan.analysis_limit.toLocaleString()} analyses / period</li>
        <li>{plan.ai_optimization_limit.toLocaleString()} AI optimizations / period</li>
        <li>{plan.history_retention_days} days of history</li>
        <li>{plan.team_member_limit.toLocaleString()} team members</li>
        {plan.private_agent_available && <li className="text-brand-400">Private agent available</li>}
      </ul>
      {isCurrent ? (
        <Button variant="secondary" disabled>
          Current plan
        </Button>
      ) : canManage && !unavailable && billingConfigured ? (
        <Button
          onClick={() => onChoose(plan.key)}
          loading={busy}
          disabled={hasStripeCustomer}
          title={hasStripeCustomer ? "Use the billing portal to change plans" : undefined}
        >
          {hasStripeCustomer ? "Managed via portal" : "Upgrade"}
        </Button>
      ) : (
        <Button variant="secondary" disabled>
          {plan.key === "enterprise" ? "Contact sales" : "Not available"}
        </Button>
      )}
    </Card>
  );
}

export function BillingPage() {
  const queryClient = useQueryClient();
  const [searchParams, setSearchParams] = useSearchParams();
  const [busyPlanKey, setBusyPlanKey] = useState<string | null>(null);
  const [portalBusy, setPortalBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [checkoutBanner, setCheckoutBanner] = useState<"success" | "canceled" | null>(null);

  const { data: workspaces } = useQuery({ queryKey: ["workspaces"], queryFn: workspaceApi.list });
  const workspace = workspaces?.[0];
  const canManage = workspace?.role === "OWNER";

  const { data: overview, isLoading } = useQuery({
    queryKey: ["billing", workspace?.id],
    queryFn: () => billingApi.getOverview(workspace!.id),
    enabled: Boolean(workspace),
  });

  const { data: invoices } = useQuery({
    queryKey: ["invoices", workspace?.id],
    queryFn: () => billingApi.listInvoices(workspace!.id),
    enabled: Boolean(workspace) && Boolean(overview?.has_stripe_customer) && canManage,
  });

  useEffect(() => {
    const checkout = searchParams.get("checkout");
    if (checkout === "success" || checkout === "canceled") {
      setCheckoutBanner(checkout);
      searchParams.delete("checkout");
      setSearchParams(searchParams, { replace: true });
      queryClient.invalidateQueries({ queryKey: ["billing", workspace?.id] });
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const handleChoosePlan = async (planKey: string) => {
    if (!workspace) return;
    setBusyPlanKey(planKey);
    setError(null);
    try {
      const { checkout_url } = await billingApi.checkout(workspace.id, planKey);
      window.location.href = checkout_url;
    } catch (e) {
      setError(extractErrorMessage(e, "Could not start checkout."));
      setBusyPlanKey(null);
    }
  };

  const handleOpenPortal = async () => {
    if (!workspace) return;
    setPortalBusy(true);
    setError(null);
    try {
      const { portal_url } = await billingApi.portal(workspace.id);
      window.location.href = portal_url;
    } catch (e) {
      setError(extractErrorMessage(e, "Could not open the billing portal."));
      setPortalBusy(false);
    }
  };

  if (isLoading || !overview) {
    return (
      <DashboardLayout>
        <p className="text-sm text-ink-400">◌ Loading billing...</p>
      </DashboardLayout>
    );
  }

  const { subscription, usage } = overview;
  const trialDaysLeft = subscription.status === "TRIALING" ? daysUntil(subscription.trial_ends_at) : null;

  return (
    <DashboardLayout>
      <div className="flex flex-col gap-6">
        <PageHeader
          eyebrow="Workspace"
          title="Billing"
          actions={
            canManage &&
            overview.has_stripe_customer && (
              <Button variant="secondary" onClick={handleOpenPortal} loading={portalBusy}>
                <CreditCard className="h-4 w-4" /> Manage billing
              </Button>
            )
          }
        />

        {checkoutBanner === "success" && (
          <Card className="border-brand-500/30 bg-brand-500/[0.06] p-4 text-sm text-brand-300">
            Subscription updated. It may take a few seconds to reflect below.
          </Card>
        )}
        {checkoutBanner === "canceled" && <Card className="p-4 text-sm text-ink-300">Checkout was canceled.</Card>}
        {error && <p className="text-sm text-red-400">{error}</p>}
        {!overview.billing_configured && (
          <Card className="border-amber-500/30 bg-amber-500/[0.06] p-4 text-sm text-amber-300">
            Billing is not configured for this deployment yet — plans are shown for reference only.
          </Card>
        )}

        <Card className="flex flex-col gap-4 p-6">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-xs uppercase tracking-wide text-ink-500">Current plan</p>
              <p className="mt-1 text-xl font-semibold text-ink-50">{subscription.plan.name}</p>
            </div>
            <Badge tone={statusTone(subscription.status)}>
              {subscription.status}
              {trialDaysLeft !== null && ` · ${trialDaysLeft}d left`}
            </Badge>
          </div>
          <div className="grid grid-cols-1 gap-4 border-t border-ink-800 pt-4 sm:grid-cols-3">
            <UsageBar label="Databases" used={usage.databases_used} limit={usage.databases_limit} />
            <UsageBar label="Analyses" used={usage.analyses_used} limit={usage.analyses_limit} />
            <UsageBar label="AI optimizations" used={usage.ai_optimizations_used} limit={usage.ai_optimizations_limit} />
          </div>
        </Card>

        <div>
          <p className="mb-3 text-[11px] font-semibold uppercase tracking-widest text-ink-500">Plans</p>
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {overview.available_plans
              .filter((p) => p.key !== "trial")
              .map((plan) => (
                <PlanCard
                  key={plan.key}
                  plan={plan}
                  isCurrent={plan.key === subscription.plan.key}
                  canManage={Boolean(canManage)}
                  billingConfigured={overview.billing_configured}
                  hasStripeCustomer={overview.has_stripe_customer}
                  onChoose={handleChoosePlan}
                  busy={busyPlanKey === plan.key}
                />
              ))}
          </div>
        </div>

        {canManage && overview.has_stripe_customer && (
          <div>
            <p className="mb-3 text-[11px] font-semibold uppercase tracking-widest text-ink-500">Invoices</p>
            {invoices && invoices.length === 0 && <p className="text-sm text-ink-400">No invoices yet.</p>}
            {invoices && invoices.length > 0 && (
              <Card className="divide-y divide-ink-800">
                {invoices.map((invoice) => (
                  <div key={invoice.id} className="flex items-center justify-between px-4 py-3 text-sm">
                    <span className="text-ink-400">{new Date(invoice.created_at).toLocaleDateString()}</span>
                    <span className="font-medium text-ink-50">
                      ${(invoice.amount_paid_cents / 100).toFixed(2)} {invoice.currency.toUpperCase()}
                    </span>
                    <span className="text-ink-500">{invoice.status}</span>
                    {invoice.hosted_invoice_url ? (
                      <a href={invoice.hosted_invoice_url} target="_blank" rel="noreferrer" className="text-brand-400 hover:text-brand-300">
                        View
                      </a>
                    ) : (
                      <span />
                    )}
                  </div>
                ))}
              </Card>
            )}
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
