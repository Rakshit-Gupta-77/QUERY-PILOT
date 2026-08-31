import { apiClient } from "./apiClient";
import type { AgentCommandStatus, AgentEnrollment, AgentStatus } from "./types";

export interface CreateAgentConnectionPayload {
  name: string;
  host: string;
  port: number;
  database_name: string;
  username: string;
}

export const agentApi = {
  createConnection: (workspaceId: string, payload: CreateAgentConnectionPayload) =>
    apiClient.post<AgentEnrollment>(`/workspaces/${workspaceId}/agents/connections`, payload).then((r) => r.data),

  list: (workspaceId: string) => apiClient.get<AgentStatus[]>(`/workspaces/${workspaceId}/agents`).then((r) => r.data),

  rotate: (workspaceId: string, connectionId: string) =>
    apiClient.post<AgentEnrollment>(`/workspaces/${workspaceId}/agents/${connectionId}/rotate`).then((r) => r.data),

  enqueueAnalyze: (workspaceId: string, connectionId: string, sql: string) =>
    apiClient
      .post<AgentCommandStatus>(`/workspaces/${workspaceId}/agents/${connectionId}/analyze`, { sql })
      .then((r) => r.data),

  getAnalyzeStatus: (workspaceId: string, connectionId: string, commandId: string) =>
    apiClient
      .get<AgentCommandStatus>(`/workspaces/${workspaceId}/agents/${connectionId}/analyze/${commandId}`)
      .then((r) => r.data),
};
