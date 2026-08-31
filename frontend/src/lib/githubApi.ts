import { apiClient } from "./apiClient";
import type { FileReview, GitHubConnection, GitHubRepository } from "./types";

export const githubApi = {
  getConnection: (workspaceId: string) =>
    apiClient.get<GitHubConnection | null>(`/workspaces/${workspaceId}/github`).then((r) => r.data),

  getInstallUrl: (workspaceId: string) =>
    apiClient.get<{ install_url: string }>(`/workspaces/${workspaceId}/github/connect`).then((r) => r.data),

  listRepositories: (workspaceId: string) =>
    apiClient.get<GitHubRepository[]>(`/workspaces/${workspaceId}/github/repositories`).then((r) => r.data),

  reviewRepository: (workspaceId: string, owner: string, repo: string) =>
    apiClient
      .post<FileReview[]>(`/workspaces/${workspaceId}/github/repositories/review`, { owner, repo })
      .then((r) => r.data),

  disconnect: (workspaceId: string) => apiClient.delete(`/workspaces/${workspaceId}/github`),
};
