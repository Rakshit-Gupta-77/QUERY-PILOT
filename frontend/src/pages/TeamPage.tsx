import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { DashboardLayout } from "../components/DashboardLayout";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { Input } from "../components/ui/Input";
import { PageHeader } from "../components/ui/PageHeader";
import { extractErrorMessage } from "../lib/apiClient";
import type { WorkspaceRole } from "../lib/types";
import { workspaceApi } from "../lib/workspaceApi";

const ROLES: WorkspaceRole[] = ["VIEWER", "DEVELOPER", "ADMIN", "OWNER"];

const inviteSchema = z.object({
  email: z.string().email("Enter a valid email"),
  role: z.enum(["VIEWER", "DEVELOPER", "ADMIN", "OWNER"]),
});
type InviteFormValues = z.infer<typeof inviteSchema>;

export function TeamPage() {
  const queryClient = useQueryClient();
  const [serverError, setServerError] = useState<string | null>(null);

  const { data: workspaces } = useQuery({ queryKey: ["workspaces"], queryFn: workspaceApi.list });
  const workspace = workspaces?.[0];
  const canManage = workspace?.role === "OWNER" || workspace?.role === "ADMIN";

  const { data: members, isLoading } = useQuery({
    queryKey: ["workspace-members", workspace?.id],
    queryFn: () => workspaceApi.listMembers(workspace!.id),
    enabled: Boolean(workspace),
  });

  const {
    register,
    handleSubmit,
    reset,
    formState: { errors, isSubmitting },
  } = useForm<InviteFormValues>({ resolver: zodResolver(inviteSchema), defaultValues: { role: "VIEWER" } });

  const onInvite = async (values: InviteFormValues) => {
    if (!workspace) return;
    setServerError(null);
    try {
      await workspaceApi.inviteMember(workspace.id, values);
      reset({ email: "", role: "VIEWER" });
      queryClient.invalidateQueries({ queryKey: ["workspace-members", workspace.id] });
    } catch (error) {
      setServerError(extractErrorMessage(error, "Could not add this member."));
    }
  };

  const changeRole = async (memberId: string, role: WorkspaceRole) => {
    if (!workspace) return;
    try {
      await workspaceApi.updateMemberRole(workspace.id, memberId, role);
      queryClient.invalidateQueries({ queryKey: ["workspace-members", workspace.id] });
    } catch (error) {
      setServerError(extractErrorMessage(error, "Could not update this member's role."));
    }
  };

  const removeMember = async (memberId: string) => {
    if (!workspace) return;
    try {
      await workspaceApi.removeMember(workspace.id, memberId);
      queryClient.invalidateQueries({ queryKey: ["workspace-members", workspace.id] });
    } catch (error) {
      setServerError(extractErrorMessage(error, "Could not remove this member."));
    }
  };

  return (
    <DashboardLayout>
      <div className="flex flex-col gap-6">
        <PageHeader eyebrow="Workspace" title="Team" />

        {canManage && (
          <Card className="p-6">
            <h2 className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">Add a member</h2>
            <p className="mt-1 text-xs text-ink-500">
              They need an existing QueryPilot account to be added to this workspace.
            </p>
            <form className="mt-4 flex flex-wrap items-end gap-3" onSubmit={handleSubmit(onInvite)}>
              <Input placeholder="teammate@company.com" {...register("email")} error={errors.email?.message} />
              <select className="rounded-md border border-ink-600 bg-ink-900 px-3 py-2 text-sm text-ink-50" {...register("role")}>
                {ROLES.map((role) => (
                  <option key={role} value={role}>
                    {role}
                  </option>
                ))}
              </select>
              <Button type="submit" loading={isSubmitting}>
                Add member
              </Button>
            </form>
            {serverError && <p className="mt-2 text-sm text-red-400">{serverError}</p>}
          </Card>
        )}

        <Card className="p-6">
          <h2 className="text-[11px] font-semibold uppercase tracking-widest text-ink-500">Members</h2>
          {isLoading && <p className="mt-4 text-sm text-ink-400">◌ Loading members...</p>}
          {members && (
            <table className="mt-4 w-full text-left text-sm">
              <thead>
                <tr className="border-b border-ink-700 text-xs uppercase tracking-wide text-ink-500">
                  <th className="pb-2 font-medium">Name</th>
                  <th className="pb-2 font-medium">Email</th>
                  <th className="pb-2 font-medium">Role</th>
                  {canManage && <th className="pb-2 font-medium" />}
                </tr>
              </thead>
              <tbody>
                {members.map((member) => (
                  <tr key={member.id} className="border-b border-ink-800 last:border-0">
                    <td className="py-2 text-ink-50">{member.full_name ?? "—"}</td>
                    <td className="py-2 text-ink-400">{member.email}</td>
                    <td className="py-2">
                      {canManage ? (
                        <select
                          className="rounded-md border border-ink-600 bg-ink-900 px-2 py-1 text-xs text-ink-50"
                          value={member.role}
                          onChange={(e) => changeRole(member.id, e.target.value as WorkspaceRole)}
                        >
                          {ROLES.map((role) => (
                            <option key={role} value={role}>
                              {role}
                            </option>
                          ))}
                        </select>
                      ) : (
                        member.role
                      )}
                    </td>
                    {canManage && (
                      <td className="py-2 text-right">
                        <button onClick={() => removeMember(member.id)} className="text-xs text-red-400 hover:text-red-300 hover:underline">
                          Remove
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Card>
      </div>
    </DashboardLayout>
  );
}
