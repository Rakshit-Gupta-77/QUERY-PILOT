export type WorkspaceRole = "OWNER" | "ADMIN" | "DEVELOPER" | "VIEWER";
export type SubscriptionStatus = "TRIALING" | "ACTIVE" | "PAST_DUE" | "CANCELED" | "EXPIRED";

export interface User {
  id: string;
  email: string;
  full_name: string | null;
  email_verified: boolean;
  is_active: boolean;
  is_superadmin: boolean;
}

export interface Plan {
  key: string;
  name: string;
  price_cents: number;
  stripe_price_id: string | null;
  database_limit: number;
  analysis_limit: number;
  ai_optimization_limit: number;
  history_retention_days: number;
  team_member_limit: number;
  private_agent_available: boolean;
  features: Record<string, boolean>;
}

export interface Subscription {
  status: SubscriptionStatus;
  trial_started_at: string | null;
  trial_ends_at: string | null;
  current_period_end: string | null;
  plan: Plan;
}

export interface Workspace {
  id: string;
  name: string;
  slug: string;
  role: WorkspaceRole;
  subscription: Subscription | null;
}

export interface WorkspaceMember {
  id: string;
  user_id: string;
  email: string;
  full_name: string | null;
  role: WorkspaceRole;
}

export interface TokenResponse {
  access_token: string;
  refresh_token: string;
  token_type: string;
}

export interface ApiErrorBody {
  error?: {
    message?: string;
    status?: number;
    details?: unknown;
  };
}

export type SSLMode = "disable" | "allow" | "prefer" | "require" | "verify-ca" | "verify-full";
export type ConnectionTestStatus = "NEVER_TESTED" | "SUCCESS" | "FAILED";

export type ConnectionMode = "DIRECT" | "AGENT";

export interface DatabaseConnection {
  id: string;
  name: string;
  host: string;
  port: number;
  database_name: string;
  username: string;
  ssl_mode: SSLMode;
  last_tested_at: string | null;
  last_test_status: ConnectionTestStatus;
  last_test_error: string | null;
  postgres_version: string | null;
  pg_stat_statements_available: boolean;
  last_discovered_at: string | null;
  table_count: number;
  connection_mode: ConnectionMode;
}

export interface TestConnectionResult {
  success: boolean;
  postgres_version: string | null;
  pg_stat_statements_available: boolean;
  error: string | null;
}

export interface DiscoveredColumn {
  column_name: string;
  data_type: string;
  is_nullable: boolean;
  is_primary_key: boolean;
  ordinal_position: number;
}

export interface DiscoveredIndex {
  index_name: string;
  index_definition: string;
  is_unique: boolean;
  is_primary: boolean;
}

export interface DiscoveredForeignKey {
  column_name: string;
  references_schema: string;
  references_table: string;
  references_column: string;
}

export interface DiscoveredTable {
  schema_name: string;
  table_name: string;
  approximate_row_count: number | null;
  columns: DiscoveredColumn[];
  indexes: DiscoveredIndex[];
  foreign_keys: DiscoveredForeignKey[];
}

export type Severity = "LOW" | "MEDIUM" | "HIGH" | "CRITICAL";
export type SqlSafetyClass = "SAFE_READ" | "MUTATING" | "DESTRUCTIVE" | "UNKNOWN";

export interface Finding {
  rule_id: string;
  title: string;
  severity: Severity;
  evidence: Record<string, unknown>;
  explanation: string;
  recommendation: string;
  confidence: number;
}

export interface PlanNode {
  "Node Type": string;
  "Relation Name"?: string;
  "Actual Total Time"?: number;
  "Actual Rows"?: number;
  "Plan Rows"?: number;
  "Actual Loops"?: number;
  Filter?: string;
  "Index Name"?: string;
  Plans?: PlanNode[];
  [key: string]: unknown;
}

export interface QueryAnalysis {
  id: string;
  raw_sql: string;
  fingerprint_text: string;
  safety_class: SqlSafetyClass;
  executed: boolean;
  plan_json: PlanNode;
  findings_json: Finding[];
  planning_time_ms: number | null;
  execution_time_ms: number | null;
  created_at: string;
}

export interface QueryStat {
  fingerprint_hash: string;
  fingerprint_text: string;
  sample_query: string;
  calls: number;
  total_exec_time_ms: number;
  mean_exec_time_ms: number;
  min_exec_time_ms: number;
  max_exec_time_ms: number;
  rows: number;
  shared_blks_hit: number;
  shared_blks_read: number;
  collected_at: string;
}

export interface IndexRecommendation {
  table: string;
  columns: string[];
  create_index_sql: string;
  rationale: string;
}

export interface Recommendation {
  id: string;
  analysis_id: string;
  summary: string;
  root_causes: string[];
  recommendations: string[];
  optimized_sql: string | null;
  index_recommendations: IndexRecommendation[];
  tradeoffs: string[];
  risks: string[];
  confidence: number;
  requires_benchmark: boolean;
  model: string;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
  created_at: string;
}

export interface Benchmark {
  id: string;
  kind: "index" | "rewrite";
  applied_sql: string | null;
  rollback_sql: string | null;
  before_execution_time_ms: number | null;
  after_execution_time_ms: number | null;
  improvement_pct: number | null;
  before_plan_json: PlanNode | null;
  after_plan_json: PlanNode | null;
  created_at: string;
}

export interface Alert {
  id: string;
  connection_id: string | null;
  alert_type: "REGRESSION" | "CONNECTION_FAILURE" | string;
  severity: Severity;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface PerformanceRegression {
  id: string;
  fingerprint_id: string;
  baseline_mean_ms: number;
  current_mean_ms: number;
  increase_pct: number;
  severity: Severity;
  detected_at: string;
  resolved: boolean;
}

export interface CategoryScore {
  score: number;
  explanation: string;
}

export interface HealthScore {
  overall: number;
  categories: Record<string, CategoryScore>;
}

export interface Usage {
  databases_used: number;
  databases_limit: number;
  analyses_used: number;
  analyses_limit: number;
  ai_optimizations_used: number;
  ai_optimizations_limit: number;
}

export interface BillingOverview {
  subscription: Subscription;
  usage: Usage;
  available_plans: Plan[];
  billing_configured: boolean;
  has_stripe_customer: boolean;
}

export interface Invoice {
  id: string;
  amount_paid_cents: number;
  currency: string;
  status: string | null;
  created_at: string;
  hosted_invoice_url: string | null;
}

export interface GitHubConnection {
  installation_id: number;
  account_login: string;
  account_type: string;
  created_at: string;
}

export interface GitHubRepository {
  id: number;
  full_name: string;
  private: boolean;
  default_branch: string;
}

export interface StaticFinding {
  statement_index: number;
  safety_class: string;
  select_star: boolean;
  snippet: string;
}

export interface FileReview {
  path: string;
  findings: StaticFinding[];
  ai_summary: string | null;
  ai_suggestions: string[];
}

export interface SlackConnection {
  team_name: string;
  default_channel_id: string | null;
  default_channel_name: string | null;
  notify_regressions: boolean;
  notify_connection_failures: boolean;
  notify_payment_failed: boolean;
  created_at: string;
}

export interface SlackChannel {
  id: string;
  name: string;
}

export type AgentConnectionStatus = "PENDING" | "CONNECTED" | "DISCONNECTED";

export interface AgentStatus {
  id: string;
  connection_id: string;
  status: AgentConnectionStatus;
  agent_version: string | null;
  postgres_version: string | null;
  pg_stat_statements_available: boolean;
  last_seen_at: string | null;
}

export interface AgentEnrollment {
  connection_id: string;
  enrollment_token: string;
}

export interface AgentCommandStatus {
  id: string;
  status: "PENDING" | "COMPLETED" | "FAILED";
  error: string | null;
}

export interface Paginated<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface AdminUser {
  id: string;
  email: string;
  full_name: string | null;
  email_verified: boolean;
  is_active: boolean;
  is_superadmin: boolean;
  last_login_at: string | null;
  created_at: string;
  workspace_count: number;
}

export interface AdminWorkspace {
  id: string;
  name: string;
  slug: string;
  member_count: number;
  plan_key: string | null;
  plan_name: string | null;
  subscription_status: string | null;
  created_at: string;
}

export interface SubscriptionOverview {
  mrr_cents: number;
  by_plan: Record<string, { plan_name: string; by_status: Record<string, number> }>;
}

export interface AIUsageByModel {
  model: string;
  recommendation_count: number;
  input_tokens: number;
  output_tokens: number;
  estimated_cost_usd: number;
}

export interface AIUsageOverview {
  since: string;
  by_model: AIUsageByModel[];
}

export interface AdminConnection {
  id: string;
  name: string;
  host: string;
  connection_mode: string;
  last_test_status: string;
  workspace_id: string;
  workspace_name: string;
  created_at: string;
}

export interface AdminAgent {
  id: string;
  workspace_id: string;
  workspace_name: string;
  connection_id: string;
  connection_name: string;
  status: string;
  agent_version: string | null;
  last_seen_at: string | null;
}

export interface FailedIntegrations {
  failed_connections: AdminConnection[];
  disconnected_agents: AdminAgent[];
}

export interface AdminAlert {
  id: string;
  workspace_id: string;
  workspace_name: string;
  alert_type: string;
  severity: string;
  title: string;
  message: string;
  is_read: boolean;
  created_at: string;
}

export interface ErrorLogEntry {
  id: string;
  path: string;
  method: string;
  status_code: number;
  error_message: string;
  created_at: string;
}

export interface AuditLogEntry {
  id: string;
  actor_email: string | null;
  workspace_name: string | null;
  action: string;
  target_type: string | null;
  target_id: string | null;
  context: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface SystemHealth {
  total_users: number;
  active_users: number;
  total_workspaces: number;
  active_subscriptions: number;
  trialing_subscriptions: number;
  total_database_connections: number;
  failed_database_connections: number;
  total_agents: number;
  unread_alerts: number;
  errors_last_24h: number;
}
