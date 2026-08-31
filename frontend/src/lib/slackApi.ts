import { apiClient } from "./apiClient";
import type { SlackChannel, SlackConnection } from "./types";

export interface UpdateSlackPreferences {
  default_channel_id?: string;
  default_channel_name?: string;
  notify_regressions?: boolean;
  notify_connection_failures?: boolean;
  notify_payment_failed?: boolean;
}

export const slackApi = {
  getConnection: (workspaceId: string) =>
    apiClient.get<SlackConnection | null>(`/workspaces/${workspaceId}/slack`).then((r) => r.data),

  getAuthorizeUrl: (workspaceId: string) =>
    apiClient.get<{ authorize_url: string }>(`/workspaces/${workspaceId}/slack/connect`).then((r) => r.data),

  listChannels: (workspaceId: string) =>
    apiClient.get<SlackChannel[]>(`/workspaces/${workspaceId}/slack/channels`).then((r) => r.data),

  updatePreferences: (workspaceId: string, payload: UpdateSlackPreferences) =>
    apiClient.patch<SlackConnection>(`/workspaces/${workspaceId}/slack`, payload).then((r) => r.data),

  sendTestMessage: (workspaceId: string) => apiClient.post(`/workspaces/${workspaceId}/slack/test`),

  disconnect: (workspaceId: string) => apiClient.delete(`/workspaces/${workspaceId}/slack`),
};
