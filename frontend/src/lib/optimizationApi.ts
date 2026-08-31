import { apiClient } from "./apiClient";
import type { Benchmark, Recommendation } from "./types";

const base = (workspaceId: string, connectionId: string, analysisId: string) =>
  `/workspaces/${workspaceId}/databases/${connectionId}/analyses/${analysisId}`;

export const optimizationApi = {
  generate: (workspaceId: string, connectionId: string, analysisId: string) =>
    apiClient.post<Recommendation>(`${base(workspaceId, connectionId, analysisId)}/recommendations`).then((r) => r.data),

  benchmarkRewrite: (workspaceId: string, connectionId: string, analysisId: string, recommendationId: string, optimizedSql: string) =>
    apiClient
      .post<Benchmark>(`${base(workspaceId, connectionId, analysisId)}/recommendations/${recommendationId}/benchmark/rewrite`, {
        optimized_sql: optimizedSql,
      })
      .then((r) => r.data),

  applyIndex: (
    workspaceId: string,
    connectionId: string,
    analysisId: string,
    recommendationId: string,
    createIndexSql: string,
    approved: boolean,
  ) =>
    apiClient
      .post<Benchmark>(`${base(workspaceId, connectionId, analysisId)}/recommendations/${recommendationId}/benchmark/apply-index`, {
        create_index_sql: createIndexSql,
        approved,
      })
      .then((r) => r.data),
};
