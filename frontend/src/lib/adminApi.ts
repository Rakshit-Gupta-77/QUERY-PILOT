import { apiClient } from "./apiClient";
import type {
  AdminAgent,
  AdminAlert,
  AdminConnection,
  AdminUser,
  AdminWorkspace,
  AIUsageOverview,
  AuditLogEntry,
  ErrorLogEntry,
  FailedIntegrations,
  Paginated,
  SubscriptionOverview,
  SystemHealth,
} from "./types";

export const adminApi = {
  listUsers: (params: { limit?: number; offset?: number; search?: string }) =>
    apiClient.get<Paginated<AdminUser>>("/admin/users", { params }).then((r) => r.data),

  suspendUser: (userId: string) => apiClient.post<AdminUser>(`/admin/users/${userId}/suspend`).then((r) => r.data),

  unsuspendUser: (userId: string) => apiClient.post<AdminUser>(`/admin/users/${userId}/unsuspend`).then((r) => r.data),

  listWorkspaces: (params: { limit?: number; offset?: number }) =>
    apiClient.get<Paginated<AdminWorkspace>>("/admin/workspaces", { params }).then((r) => r.data),

  subscriptionOverview: () => apiClient.get<SubscriptionOverview>("/admin/subscriptions/overview").then((r) => r.data),

  aiUsageOverview: (days = 30) => apiClient.get<AIUsageOverview>("/admin/usage/ai", { params: { days } }).then((r) => r.data),

  listDatabaseConnections: (params: { limit?: number; offset?: number }) =>
    apiClient.get<Paginated<AdminConnection>>("/admin/database-connections", { params }).then((r) => r.data),

  listAgents: () => apiClient.get<AdminAgent[]>("/admin/agents").then((r) => r.data),

  failedIntegrations: () => apiClient.get<FailedIntegrations>("/admin/failed-integrations").then((r) => r.data),

  listAlerts: (params: { limit?: number; offset?: number }) =>
    apiClient.get<Paginated<AdminAlert>>("/admin/alerts", { params }).then((r) => r.data),

  listErrorLogs: (params: { limit?: number; offset?: number }) =>
    apiClient.get<Paginated<ErrorLogEntry>>("/admin/error-logs", { params }).then((r) => r.data),

  listAuditLogs: (params: { limit?: number; offset?: number }) =>
    apiClient.get<Paginated<AuditLogEntry>>("/admin/audit-logs", { params }).then((r) => r.data),

  systemHealth: () => apiClient.get<SystemHealth>("/admin/system-health").then((r) => r.data),
};
