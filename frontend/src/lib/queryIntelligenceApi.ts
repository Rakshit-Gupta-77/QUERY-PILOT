import { apiClient } from "./apiClient";
import type { QueryAnalysis, QueryStat } from "./types";

export const queryIntelligenceApi = {
  analyze: (workspaceId: string, connectionId: string, sql: string) =>
    apiClient
      .post<QueryAnalysis>(`/workspaces/${workspaceId}/databases/${connectionId}/analyze`, { sql })
      .then((r) => r.data),

  listAnalyses: (workspaceId: string, connectionId: string) =>
    apiClient
      .get<QueryAnalysis[]>(`/workspaces/${workspaceId}/databases/${connectionId}/analyses`)
      .then((r) => r.data),

  getAnalysis: (workspaceId: string, connectionId: string, analysisId: string) =>
    apiClient
      .get<QueryAnalysis>(`/workspaces/${workspaceId}/databases/${connectionId}/analyses/${analysisId}`)
      .then((r) => r.data),

  collectStats: (workspaceId: string, connectionId: string) =>
    apiClient
      .post<{ collected_count: number }>(`/workspaces/${workspaceId}/databases/${connectionId}/query-stats/collect`)
      .then((r) => r.data),

  listStats: (workspaceId: string, connectionId: string) =>
    apiClient
      .get<QueryStat[]>(`/workspaces/${workspaceId}/databases/${connectionId}/query-stats`)
      .then((r) => r.data),
};
