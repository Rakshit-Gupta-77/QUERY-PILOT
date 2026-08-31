import { apiClient } from "./apiClient";
import type { Workspace, WorkspaceMember, WorkspaceRole } from "./types";

export const workspaceApi = {
  list: () => apiClient.get<Workspace[]>("/workspaces").then((r) => r.data),

  listMembers: (workspaceId: string) =>
    apiClient.get<WorkspaceMember[]>(`/workspaces/${workspaceId}/members`).then((r) => r.data),

  inviteMember: (workspaceId: string, payload: { email: string; role: WorkspaceRole }) =>
    apiClient.post<WorkspaceMember>(`/workspaces/${workspaceId}/members`, payload).then((r) => r.data),

  updateMemberRole: (workspaceId: string, memberId: string, role: WorkspaceRole) =>
    apiClient
      .patch<WorkspaceMember>(`/workspaces/${workspaceId}/members/${memberId}`, { role })
      .then((r) => r.data),

  removeMember: (workspaceId: string, memberId: string) =>
    apiClient.delete(`/workspaces/${workspaceId}/members/${memberId}`),
};
