import { apiClient } from "./apiClient";
import type { DatabaseConnection, DiscoveredTable, SSLMode, TestConnectionResult } from "./types";

export interface CreateDatabaseConnectionPayload {
  name: string;
  host: string;
  port: number;
  database_name: string;
  username: string;
  password: string;
  ssl_mode: SSLMode;
}

export const databaseApi = {
  list: (workspaceId: string) =>
    apiClient.get<DatabaseConnection[]>(`/workspaces/${workspaceId}/databases`).then((r) => r.data),

  create: (workspaceId: string, payload: CreateDatabaseConnectionPayload) =>
    apiClient.post<DatabaseConnection>(`/workspaces/${workspaceId}/databases`, payload).then((r) => r.data),

  test: (workspaceId: string, connectionId: string) =>
    apiClient
      .post<TestConnectionResult>(`/workspaces/${workspaceId}/databases/${connectionId}/test`)
      .then((r) => r.data),

  discover: (workspaceId: string, connectionId: string) =>
    apiClient
      .post<DatabaseConnection>(`/workspaces/${workspaceId}/databases/${connectionId}/discover`)
      .then((r) => r.data),

  getSchema: (workspaceId: string, connectionId: string) =>
    apiClient
      .get<DiscoveredTable[]>(`/workspaces/${workspaceId}/databases/${connectionId}/schema`)
      .then((r) => r.data),

  remove: (workspaceId: string, connectionId: string) =>
    apiClient.delete(`/workspaces/${workspaceId}/databases/${connectionId}`),
};
