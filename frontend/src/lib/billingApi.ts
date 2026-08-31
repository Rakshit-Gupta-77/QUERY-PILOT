import { apiClient } from "./apiClient";
import type { BillingOverview, Invoice } from "./types";

export const billingApi = {
  getOverview: (workspaceId: string) =>
    apiClient.get<BillingOverview>(`/workspaces/${workspaceId}/billing`).then((r) => r.data),

  checkout: (workspaceId: string, planKey: string) =>
    apiClient
      .post<{ checkout_url: string }>(`/workspaces/${workspaceId}/billing/checkout`, { plan_key: planKey })
      .then((r) => r.data),

  portal: (workspaceId: string) =>
    apiClient.post<{ portal_url: string }>(`/workspaces/${workspaceId}/billing/portal`).then((r) => r.data),

  listInvoices: (workspaceId: string) =>
    apiClient.get<Invoice[]>(`/workspaces/${workspaceId}/billing/invoices`).then((r) => r.data),
};
