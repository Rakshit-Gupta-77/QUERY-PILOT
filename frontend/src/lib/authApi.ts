import { apiClient } from "./apiClient";
import type { TokenResponse, User } from "./types";

export const authApi = {
  signup: (payload: { email: string; password: string; full_name?: string; workspace_name: string }) =>
    apiClient.post<User>("/auth/signup", payload).then((r) => r.data),

  login: (payload: { email: string; password: string }) =>
    apiClient.post<TokenResponse>("/auth/login", payload).then((r) => r.data),

  logout: (refreshToken: string) => apiClient.post("/auth/logout", { refresh_token: refreshToken }),

  me: () => apiClient.get<User>("/auth/me").then((r) => r.data),

  verifyEmail: (token: string) => apiClient.post<User>("/auth/verify-email", { token }).then((r) => r.data),

  forgotPassword: (email: string) => apiClient.post("/auth/forgot-password", { email }),

  resetPassword: (payload: { token: string; new_password: string }) =>
    apiClient.post("/auth/reset-password", payload),

  changePassword: (payload: { current_password: string; new_password: string }) =>
    apiClient.post("/auth/change-password", payload),
};
