import { zodResolver } from "@hookform/resolvers/zod";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { ChevronDown, ChevronRight, Copy, Database, KeyRound, Plus, Terminal } from "lucide-react";
import { useState } from "react";
import { useForm } from "react-hook-form";
import { z } from "zod";
import { DashboardLayout } from "../components/DashboardLayout";
import { HealthScoreCard } from "../components/HealthScoreCard";
import { Badge } from "../components/ui/Badge";
import { Button } from "../components/ui/Button";
import { Card } from "../components/ui/Card";
import { EmptyState } from "../components/ui/EmptyState";
import { Input } from "../components/ui/Input";
import { PageHeader } from "../components/ui/PageHeader";
import { apiClient, extractErrorMessage } from "../lib/apiClient";
import { agentApi } from "../lib/agentApi";
import { databaseApi } from "../lib/databaseApi";
import { monitoringApi } from "../lib/monitoringApi";
import type { AgentEnrollment, AgentStatus, DatabaseConnection, DiscoveredTable, SSLMode } from "../lib/types";
import { workspaceApi } from "../lib/workspaceApi";

const SSL_MODES: SSLMode[] = ["disable", "allow", "prefer", "require", "verify-ca", "verify-full"];

const connectionSchema = z.object({
  name: z.string().min(1, "Required"),
  host: z.string().min(1, "Required"),
  port: z.number().int().min(1).max(65535),
  database_name: z.string().min(1, "Required"),
  username: z.string().min(1, "Required"),
  password: z.string().min(1, "Required"),
  ssl_mode: z.enum(["disable", "allow", "prefer", "require", "verify-ca", "verify-full"]),
});
type ConnectionFormValues = z.infer<typeof connectionSchema>;

const agentConnectionSchema = z.object({
  name: z.string().min(1, "Required"),
  host: z.string().min(1, "Required"),
  port: z.number().int().min(1).max(65535),
  database_name: z.string().min(1, "Required"),
  username: z.string().min(1, "Required"),
});
type AgentConnectionFormValues = z.infer<typeof agentConnectionSchema>;

function StatusBadge({ connection }: { connection: DatabaseConnection }) {
  if (connection.last_test_status === "SUCCESS") {
    return (
      <Badge tone="green" dot>
        Connected
      </Badge>
    );
  }
  if (connection.last_test_status === "FAILED") {
    return <Badge tone="red">Failed</Badge>;
  }
  return <Badge tone="slate">Not tested</Badge>;
}

function AgentStatusBadge({ status }: { status: AgentStatus["status"] | undefined }) {
  if (status === "CONNECTED") {
    return (
      <Badge tone="green" dot>
        Connected
      </Badge>
    );
  }
  if (status === "DISCONNECTED") {
    return <Badge tone="red">Disconnected</Badge>;
  }
  return <Badge tone="amber">Pending enrollment</Badge>;
}

function EnrollmentPanel({ enrollment, onDismiss }: { enrollment: AgentEnrollment; onDismiss: () => void }) {
  const [copied, setCopied] = useState(false);
  // The agent's --backend-url must be the API's bare origin (it appends /api/v1/agent/*
  // itself) — never window.location.origin, which is the frontend's own domain and, on a
  // split deployment (e.g. Vercel + Render), points nowhere near the actual backend.
  const backendOrigin = new URL(apiClient.defaults.baseURL ?? window.location.origin).origin;
  const command = `querypilot-agent --enrollment-token=${enrollment.enrollment_token} --backend-url=${backendOrigin}`;

  const handleCopy = async () => {
    await navigator.clipboard.writeText(command);
    setCopied(true);
    setTimeout(() => setCopied(false), 2000);
  };

  return (
    <Card className="border-brand-500/30 bg-brand-500/[0.05] p-5">
      <div className="flex items-center gap-2 text-sm font-semibold text-brand-300">
        <KeyRound className="h-4 w-4" /> One-time enrollment token
      </div>
      <p className="mt-1.5 text-xs text-ink-400">
        This token is shown only once. Run the private agent inside your own network with it — QueryPilot never
        receives your database credentials.
      </p>
      <div className="mt-3 flex items-center gap-2 rounded-md border border-ink-700 bg-ink-950 p-3 font-mono text-xs text-ink-200">
        <Terminal className="h-3.5 w-3.5 shrink-0 text-ink-500" />
        <span className="overflow-x-auto whitespace-nowrap">{command}</span>
      </div>
      <div className="mt-3 flex items-center gap-2">
        <Button variant="secondary" onClick={handleCopy}>
          <Copy className="h-3.5 w-3.5" /> {copied ? "Copied" : "Copy command"}
        </Button>
        <Button variant="ghost" onClick={onDismiss}>
          Done
        </Button>
      </div>
    </Card>
  );
}

function SchemaTable({ table }: { table: DiscoveredTable }) {
  return (
    <div className="rounded-md border border-ink-700 bg-ink-900/60 p-3">
      <p className="font-mono text-sm font-medium text-ink-100">
        {table.schema_name}.{table.table_name}
        {table.approximate_row_count !== null && (
          <span className="ml-2 text-xs font-normal text-ink-500">
            ~{table.approximate_row_count.toLocaleString()} rows
          </span>
        )}
      </p>
      <table className="mt-2 w-full text-left text-xs">
        <thead>
          <tr className="text-ink-500">
            <th className="pb-1 pr-4 font-medium">Column</th>
            <th className="pb-1 pr-4 font-medium">Type</th>
            <th className="pb-1 font-medium">Flags</th>
          </tr>
        </thead>
        <tbody>
          {table.columns.map((col) => (
            <tr key={col.column_name} className="text-ink-300">
              <td className="pr-4 py-0.5 font-mono">{col.column_name}</td>
              <td className="pr-4 py-0.5 text-ink-500">{col.data_type}</td>
              <td className="py-0.5">
                {col.is_primary_key && <span className="mr-1 rounded bg-brand-500/10 px-1 text-brand-300">PK</span>}
                {!col.is_nullable && <span className="rounded bg-ink-700 px-1 text-ink-400">NOT NULL</span>}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {table.indexes.length > 0 && <p className="mt-2 text-xs text-ink-500">{table.indexes.length} index(es)</p>}
    </div>
  );
}

function ConnectionRow({
  workspaceId,
  connection,
  agentStatus,
  canManage,
}: {
  workspaceId: string;
  connection: DatabaseConnection;
  agentStatus: AgentStatus | undefined;
  canManage: boolean;
}) {
  const queryClient = useQueryClient();
  const [expanded, setExpanded] = useState(false);
  const [busy, setBusy] = useState<"test" | "discover" | "delete" | "rotate" | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [rotated, setRotated] = useState<AgentEnrollment | null>(null);
  const isAgent = connection.connection_mode === "AGENT";

  const { data: schema, refetch: refetchSchema } = useQuery({
    queryKey: ["database-schema", connection.id],
    queryFn: () => databaseApi.getSchema(workspaceId, connection.id),
    enabled: expanded && connection.table_count > 0 && !isAgent,
  });

  const { data: health } = useQuery({
    queryKey: ["health-score", connection.id],
    queryFn: () => monitoringApi.getHealthScore(workspaceId, connection.id),
    enabled: expanded && !isAgent,
  });

  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["databases", workspaceId] });

  const handleTest = async () => {
    setBusy("test");
    setError(null);
    try {
      await databaseApi.test(workspaceId, connection.id);
      invalidate();
    } catch (e) {
      setError(extractErrorMessage(e, "Could not test this connection."));
    } finally {
      setBusy(null);
    }
  };

  const handleDiscover = async () => {
    setBusy("discover");
    setError(null);
    try {
      await databaseApi.discover(workspaceId, connection.id);
      invalidate();
      await refetchSchema();
    } catch (e) {
      setError(extractErrorMessage(e, "Could not discover the schema for this connection."));
    } finally {
      setBusy(null);
    }
  };

  const handleDelete = async () => {
    setBusy("delete");
    try {
      await databaseApi.remove(workspaceId, connection.id);
      invalidate();
    } catch (e) {
      setError(extractErrorMessage(e, "Could not remove this connection."));
      setBusy(null);
    }
  };

  const handleRotate = async () => {
    setBusy("rotate");
    setError(null);
    try {
      const enrollment = await agentApi.rotate(workspaceId, connection.id);
      setRotated(enrollment);
    } catch (e) {
      setError(extractErrorMessage(e, "Could not rotate this agent's key."));
    } finally {
      setBusy(null);
    }
  };

  return (
    <Card className="p-4">
      <div className="flex items-center justify-between">
        <button className="flex flex-1 items-center gap-2 text-left" onClick={() => setExpanded((v) => !v)}>
          {expanded ? <ChevronDown className="h-4 w-4 text-ink-500" /> : <ChevronRight className="h-4 w-4 text-ink-500" />}
          <div>
            <div className="flex items-center gap-2">
              <p className="text-sm font-medium text-ink-50">{connection.name}</p>
              {isAgent && <Badge tone="blue">Private agent</Badge>}
            </div>
            <p className="font-mono text-xs text-ink-500">
              {connection.username}@{connection.host}:{connection.port}/{connection.database_name}
            </p>
          </div>
        </button>
        <div className="flex items-center gap-3">
          {isAgent ? <AgentStatusBadge status={agentStatus?.status} /> : <StatusBadge connection={connection} />}
          {!isAgent && <span className="text-xs text-ink-500">{connection.table_count} tables</span>}
        </div>
      </div>

      {expanded && (
        <div className="mt-4 border-t border-ink-700 pt-4">
          {isAgent ? (
            <div className="flex flex-col gap-3">
              <div className="grid grid-cols-2 gap-4 text-xs sm:grid-cols-3">
                <div>
                  <p className="text-ink-500">Agent version</p>
                  <p className="mt-0.5 font-mono text-ink-200">{agentStatus?.agent_version ?? "—"}</p>
                </div>
                <div>
                  <p className="text-ink-500">Postgres version</p>
                  <p className="mt-0.5 font-mono text-ink-200">{agentStatus?.postgres_version?.split(",")[0] ?? "—"}</p>
                </div>
                <div>
                  <p className="text-ink-500">Last seen</p>
                  <p className="mt-0.5 text-ink-200">
                    {agentStatus?.last_seen_at ? new Date(agentStatus.last_seen_at).toLocaleString() : "Never"}
                  </p>
                </div>
              </div>
              {canManage && (
                <Button variant="secondary" onClick={handleRotate} loading={busy === "rotate"}>
                  <KeyRound className="h-3.5 w-3.5" /> Rotate enrollment key
                </Button>
              )}
              {rotated && <EnrollmentPanel enrollment={rotated} onDismiss={() => setRotated(null)} />}
              <p className="text-xs text-ink-500">
                Query analysis for agent-connected databases runs from the Queries page.
              </p>
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-2">
                <Button variant="secondary" onClick={handleTest} loading={busy === "test"}>
                  Test connection
                </Button>
                <Button
                  variant="secondary"
                  onClick={handleDiscover}
                  loading={busy === "discover"}
                  disabled={connection.last_test_status !== "SUCCESS"}
                >
                  Discover schema
                </Button>
                <Button variant="danger" onClick={handleDelete} loading={busy === "delete"}>
                  Remove
                </Button>
              </div>
              {connection.last_test_error && !error && <p className="mt-2 text-sm text-red-400">{connection.last_test_error}</p>}
              {connection.postgres_version && (
                <p className="mt-2 text-xs text-ink-500">
                  {connection.postgres_version.split(",")[0]} ·{" "}
                  {connection.pg_stat_statements_available ? "pg_stat_statements available" : "pg_stat_statements not installed"}
                </p>
              )}
              {health && (
                <div className="mt-4">
                  <HealthScoreCard health={health} />
                </div>
              )}
              {schema && schema.length > 0 && (
                <div className="mt-4 flex flex-col gap-3">
                  {schema.map((table) => (
                    <SchemaTable key={`${table.schema_name}.${table.table_name}`} table={table} />
                  ))}
                </div>
              )}
              {connection.table_count === 0 && connection.last_test_status === "SUCCESS" && (
                <p className="mt-3 text-sm text-ink-500">Run schema discovery to see tables here.</p>
              )}
            </>
          )}
          {error && <p className="mt-2 text-sm text-red-400">{error}</p>}
        </div>
      )}
    </Card>
  );
}

export function DatabasesPage() {
  const queryClient = useQueryClient();
  const [showForm, setShowForm] = useState(false);
  const [mode, setMode] = useState<"DIRECT" | "AGENT">("DIRECT");
  const [serverError, setServerError] = useState<string | null>(null);
  const [enrollment, setEnrollment] = useState<AgentEnrollment | null>(null);

  const { data: workspaces } = useQuery({ queryKey: ["workspaces"], queryFn: workspaceApi.list });
  const workspace = workspaces?.[0];
  const canManage = workspace?.role === "OWNER" || workspace?.role === "ADMIN";

  const { data: connections, isLoading } = useQuery({
    queryKey: ["databases", workspace?.id],
    queryFn: () => databaseApi.list(workspace!.id),
    enabled: Boolean(workspace),
  });

  const { data: agents } = useQuery({
    queryKey: ["agents", workspace?.id],
    queryFn: () => agentApi.list(workspace!.id),
    enabled: Boolean(workspace) && Boolean(connections?.some((c) => c.connection_mode === "AGENT")),
  });
  const agentByConnectionId = new Map((agents ?? []).map((a) => [a.connection_id, a]));

  const directForm = useForm<ConnectionFormValues>({
    resolver: zodResolver(connectionSchema),
    defaultValues: { port: 5432, ssl_mode: "prefer" },
  });

  const agentForm = useForm<AgentConnectionFormValues>({
    resolver: zodResolver(agentConnectionSchema),
    defaultValues: { port: 5432 },
  });

  const onSubmitDirect = async (values: ConnectionFormValues) => {
    if (!workspace) return;
    setServerError(null);
    try {
      await databaseApi.create(workspace.id, values);
      directForm.reset({ name: "", host: "", port: 5432, database_name: "", username: "", password: "", ssl_mode: "prefer" });
      setShowForm(false);
      queryClient.invalidateQueries({ queryKey: ["databases", workspace.id] });
    } catch (e) {
      setServerError(extractErrorMessage(e, "Could not add this database."));
    }
  };

  const onSubmitAgent = async (values: AgentConnectionFormValues) => {
    if (!workspace) return;
    setServerError(null);
    try {
      const result = await agentApi.createConnection(workspace.id, values);
      setEnrollment(result);
      agentForm.reset({ name: "", host: "", port: 5432, database_name: "", username: "" });
      setShowForm(false);
      queryClient.invalidateQueries({ queryKey: ["databases", workspace.id] });
    } catch (e) {
      setServerError(extractErrorMessage(e, "Could not create this agent connection."));
    }
  };

  return (
    <DashboardLayout>
      <div className="flex flex-col gap-6">
        <PageHeader
          eyebrow="Infrastructure"
          title="Databases"
          description="Connect directly, or run a private agent inside your own network."
          actions={
            canManage && (
              <Button onClick={() => setShowForm((v) => !v)}>
                <Plus className="h-4 w-4" /> Connect database
              </Button>
            )
          }
        />

        {enrollment && <EnrollmentPanel enrollment={enrollment} onDismiss={() => setEnrollment(null)} />}

        {showForm && (
          <Card className="p-6">
            <div className="mb-4 inline-flex rounded-md border border-ink-700 bg-ink-900 p-0.5 text-xs font-medium">
              <button
                className={`rounded px-3 py-1.5 transition-colors ${mode === "DIRECT" ? "bg-brand-500 text-ink-950" : "text-ink-400 hover:text-ink-100"}`}
                onClick={() => setMode("DIRECT")}
                type="button"
              >
                Direct connection
              </button>
              <button
                className={`rounded px-3 py-1.5 transition-colors ${mode === "AGENT" ? "bg-brand-500 text-ink-950" : "text-ink-400 hover:text-ink-100"}`}
                onClick={() => setMode("AGENT")}
                type="button"
              >
                Private agent
              </button>
            </div>

            {mode === "DIRECT" ? (
              <>
                <p className="text-xs text-ink-500">
                  We recommend connecting with a read-only PostgreSQL user. QueryPilot never requires superuser access.
                </p>
                <form className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2" onSubmit={directForm.handleSubmit(onSubmitDirect)}>
                  <Input label="Connection name" placeholder="Production DB" {...directForm.register("name")} error={directForm.formState.errors.name?.message} />
                  <Input label="Host" placeholder="db.example.com" {...directForm.register("host")} error={directForm.formState.errors.host?.message} />
                  <Input label="Port" type="number" {...directForm.register("port", { valueAsNumber: true })} error={directForm.formState.errors.port?.message} />
                  <Input label="Database name" {...directForm.register("database_name")} error={directForm.formState.errors.database_name?.message} />
                  <Input label="Username" {...directForm.register("username")} error={directForm.formState.errors.username?.message} />
                  <Input label="Password" type="password" {...directForm.register("password")} error={directForm.formState.errors.password?.message} />
                  <div className="flex flex-col gap-1.5">
                    <label className="text-xs font-medium uppercase tracking-wide text-ink-300">SSL mode</label>
                    <select className="rounded-md border border-ink-600 bg-ink-900 px-3 py-2 text-sm text-ink-50" {...directForm.register("ssl_mode")}>
                      {SSL_MODES.map((m) => (
                        <option key={m} value={m}>
                          {m}
                        </option>
                      ))}
                    </select>
                  </div>
                  <div className="md:col-span-2">
                    {serverError && <p className="mb-2 text-sm text-red-400">{serverError}</p>}
                    <Button type="submit" loading={directForm.formState.isSubmitting}>
                      Save connection
                    </Button>
                  </div>
                </form>
              </>
            ) : (
              <>
                <p className="text-xs text-ink-500">
                  The agent connects to this database using local credentials — no password ever leaves your network.
                  You'll get a one-time enrollment command after saving.
                </p>
                <form className="mt-4 grid grid-cols-1 gap-3 md:grid-cols-2" onSubmit={agentForm.handleSubmit(onSubmitAgent)}>
                  <Input label="Connection name" placeholder="Production DB" {...agentForm.register("name")} error={agentForm.formState.errors.name?.message} />
                  <Input label="Host" placeholder="db.internal" {...agentForm.register("host")} error={agentForm.formState.errors.host?.message} />
                  <Input label="Port" type="number" {...agentForm.register("port", { valueAsNumber: true })} error={agentForm.formState.errors.port?.message} />
                  <Input label="Database name" {...agentForm.register("database_name")} error={agentForm.formState.errors.database_name?.message} />
                  <Input label="Username" {...agentForm.register("username")} error={agentForm.formState.errors.username?.message} />
                  <div className="md:col-span-2">
                    {serverError && <p className="mb-2 text-sm text-red-400">{serverError}</p>}
                    <Button type="submit" loading={agentForm.formState.isSubmitting}>
                      Create agent connection
                    </Button>
                  </div>
                </form>
              </>
            )}
          </Card>
        )}

        {isLoading && <p className="text-sm text-ink-400">◌ Loading databases...</p>}

        {connections && connections.length === 0 && !showForm && (
          <EmptyState
            icon={Database}
            title="No databases connected"
            description="Connect your first PostgreSQL database to start analyzing query performance."
          />
        )}

        {connections && connections.length > 0 && (
          <div className="flex flex-col gap-3">
            {connections.map((connection) => (
              <ConnectionRow
                key={connection.id}
                workspaceId={workspace!.id}
                connection={connection}
                agentStatus={agentByConnectionId.get(connection.id)}
                canManage={Boolean(canManage)}
              />
            ))}
          </div>
        )}
      </div>
    </DashboardLayout>
  );
}
