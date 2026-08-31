import { apiClient } from "./apiClient";
import type { Alert, HealthScore, PerformanceRegression } from "./types";

export const monitoringApi = {
  listAlerts: (workspaceId: string, unreadOnly = false) =>
    apiClient
      .get<Alert[]>(`/workspaces/${workspaceId}/alerts`, { params: { unread_only: unreadOnly } })
      .then((r) => r.data),

  markAlertRead: (workspaceId: string, alertId: string) =>
    apiClient.post<Alert>(`/workspaces/${workspaceId}/alerts/${alertId}/read`).then((r) => r.data),

  getHealthScore: (workspaceId: string, connectionId: string) =>
    apiClient
      .get<HealthScore>(`/workspaces/${workspaceId}/databases/${connectionId}/health-score`)
      .then((r) => r.data),

  listRegressions: (workspaceId: string, connectionId: string) =>
    apiClient
      .get<PerformanceRegression[]>(`/workspaces/${workspaceId}/databases/${connectionId}/regressions`)
      .then((r) => r.data),
};
