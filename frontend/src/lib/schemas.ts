import { z } from "zod";

export const MembershipSummarySchema = z.object({
  organization_id: z.string(),
  organization_name: z.string(),
  organization_slug: z.string(),
  role: z.string(),
});

export const CurrentUserSchema = z.object({
  id: z.string(),
  email: z.string(),
  full_name: z.string(),
  is_active: z.boolean(),
  is_platform_admin: z.boolean(),
  created_at: z.string(),
  memberships: z.array(MembershipSummarySchema),
});

export const TokenPairSchema = z.object({
  access_token: z.string(),
  refresh_token: z.string(),
  token_type: z.string(),
  expires_in_seconds: z.number(),
});

export const OrganizationSchema = z.object({
  id: z.string(),
  name: z.string(),
  slug: z.string(),
  status: z.string(),
  created_at: z.string(),
  updated_at: z.string(),
});

export const OrgMemberSchema = z.object({
  id: z.string(),
  organization_id: z.string(),
  user_id: z.string(),
  role: z.string(),
  created_at: z.string(),
  email: z.string().nullable().optional(),
  full_name: z.string().nullable().optional(),
});

export const ProviderSchema = z.object({
  id: z.string(),
  slug: z.string(),
  display_name: z.string(),
  base_url: z.string(),
  is_enabled: z.boolean(),
  is_local: z.boolean(),
  healthy: z.boolean(),
  health_detail: z.string(),
  latency_ms: z.number(),
  capabilities: z.record(z.string(), z.boolean()),
});

export const ModelSchema = z.object({
  id: z.string(),
  provider_id: z.string(),
  provider_slug: z.string(),
  model_key: z.string(),
  display_name: z.string(),
  context_window: z.number(),
  input_cost_micro_usd_per_1k: z.number(),
  output_cost_micro_usd_per_1k: z.number(),
  capabilities: z.record(z.string(), z.unknown()),
  is_enabled: z.boolean(),
});

export const FallbackTargetSchema = z.object({
  provider: z.string(),
  model: z.string(),
});

export const RoutingPolicySchema = z.object({
  id: z.string(),
  organization_id: z.string(),
  name: z.string(),
  alias: z.string(),
  strategy: z.string(),
  task_type: z.string().nullable(),
  explicit_provider: z.string().nullable(),
  explicit_model: z.string().nullable(),
  fallback_chain: z.array(FallbackTargetSchema),
  retry_max_attempts: z.number(),
  timeout_ms: z.number(),
  is_default: z.boolean(),
  is_enabled: z.boolean(),
  created_at: z.string(),
  updated_at: z.string(),
});

export const ApiKeySchema = z.object({
  id: z.string(),
  organization_id: z.string(),
  created_by_user_id: z.string(),
  name: z.string(),
  masked_key: z.string(),
  scopes: z.array(z.string()),
  allowed_models: z.array(z.string()).nullable(),
  rate_limit_rpm_override: z.number().nullable(),
  rate_limit_tpm_override: z.number().nullable(),
  expires_at: z.string().nullable(),
  last_used_at: z.string().nullable(),
  revoked_at: z.string().nullable(),
  created_at: z.string(),
});

export const ApiKeyCreatedSchema = ApiKeySchema.extend({
  api_key: z.string(),
});

export const BudgetSchema = z.object({
  id: z.string(),
  organization_id: z.string(),
  user_id: z.string().nullable(),
  period: z.string(),
  limit_micro_usd: z.number(),
  spent_micro_usd: z.number(),
  reserved_micro_usd: z.number(),
  period_start: z.string(),
  period_end: z.string(),
  hard_limit: z.boolean(),
  alert_threshold_pct: z.number(),
  updated_at: z.string(),
});

export const UsageSummarySchema = z.object({
  total_requests: z.number(),
  successful_requests: z.number(),
  failed_requests: z.number(),
  total_tokens: z.number(),
  prompt_tokens: z.number(),
  completion_tokens: z.number(),
  estimated_cost_micro_usd: z.number(),
  avg_latency_ms: z.number(),
  fallback_count: z.number(),
  fallback_rate_pct: z.number(),
  providers_healthy: z.number(),
  providers_total: z.number(),
  by_provider: z.array(
    z.object({
      provider: z.string(),
      requests: z.number(),
      tokens: z.number(),
      cost_micro_usd: z.number(),
    }),
  ),
  by_model: z.array(
    z.object({
      model: z.string(),
      requests: z.number(),
      tokens: z.number(),
      cost_micro_usd: z.number(),
    }),
  ),
});

export const UsageTimeseriesSchema = z.object({
  days: z.number(),
  buckets: z.array(
    z.object({
      date: z.string(),
      requests: z.number(),
      tokens: z.number(),
      cost_micro_usd: z.number(),
      avg_latency_ms: z.number(),
    }),
  ),
});

export const RequestAttemptSchema = z.object({
  id: z.string(),
  attempt_number: z.number(),
  provider_slug: z.string(),
  model_key: z.string(),
  outcome: z.string(),
  http_status: z.number().nullable(),
  latency_ms: z.number(),
  error_class: z.string().nullable(),
  error_message_safe: z.string().nullable(),
  is_retry: z.boolean(),
  is_fallback: z.boolean(),
  created_at: z.string(),
});

export const GatewayRequestSchema = z.object({
  id: z.string(),
  request_id: z.string(),
  organization_id: z.string(),
  user_id: z.string().nullable(),
  api_key_id: z.string(),
  requested_model: z.string(),
  final_provider: z.string().nullable(),
  final_model: z.string().nullable(),
  status: z.string(),
  http_status: z.number(),
  fallback_used: z.boolean(),
  attempt_count: z.number(),
  latency_ms: z.number(),
  prompt_tokens: z.number(),
  completion_tokens: z.number(),
  cost_micro_usd: z.number(),
  error_code: z.string().nullable(),
  metadata_redacted: z.record(z.string(), z.unknown()),
  created_at: z.string(),
});

export const GatewayRequestListSchema = z.object({
  items: z.array(GatewayRequestSchema),
  total: z.number(),
  limit: z.number(),
  offset: z.number(),
});

export const GatewayRequestDetailSchema = GatewayRequestSchema.extend({
  attempts: z.array(RequestAttemptSchema),
});

export const AuditLogListSchema = z.object({
  items: z.array(
    z.object({
      id: z.string(),
      organization_id: z.string().nullable(),
      actor_user_id: z.string().nullable(),
      action: z.string(),
      resource_type: z.string(),
      resource_id: z.string(),
      ip_address: z.string().nullable(),
      diff_redacted: z.record(z.string(), z.unknown()),
      created_at: z.string(),
    }),
  ),
  total: z.number(),
  limit: z.number(),
  offset: z.number(),
});

export const PlaygroundAttemptSchema = z.object({
  attempt_number: z.number(),
  provider: z.string(),
  model: z.string(),
  outcome: z.string(),
  latency_ms: z.number(),
  is_retry: z.boolean(),
  is_fallback: z.boolean(),
  failure_category: z.string().nullable(),
  error_message_safe: z.string().nullable(),
});

export const PlaygroundChatResponseSchema = z.object({
  request_id: z.string(),
  provider: z.string(),
  model: z.string(),
  content: z.string(),
  finish_reason: z.string().nullable(),
  prompt_tokens: z.number(),
  completion_tokens: z.number(),
  total_tokens: z.number(),
  estimated_cost_micro_usd: z.number(),
  latency_ms: z.number(),
  fallback_used: z.boolean(),
  attempts: z.array(PlaygroundAttemptSchema),
});

export type CurrentUser = z.infer<typeof CurrentUserSchema>;
export type Organization = z.infer<typeof OrganizationSchema>;
export type OrgMember = z.infer<typeof OrgMemberSchema>;
export type ProviderItem = z.infer<typeof ProviderSchema>;
export type ModelItem = z.infer<typeof ModelSchema>;
export type RoutingPolicy = z.infer<typeof RoutingPolicySchema>;
export type ApiKeyItem = z.infer<typeof ApiKeySchema>;
export type ApiKeyCreated = z.infer<typeof ApiKeyCreatedSchema>;
export type BudgetItem = z.infer<typeof BudgetSchema>;
export type UsageSummary = z.infer<typeof UsageSummarySchema>;
export type UsageTimeseries = z.infer<typeof UsageTimeseriesSchema>;
export type GatewayRequest = z.infer<typeof GatewayRequestSchema>;
export type GatewayRequestDetail = z.infer<typeof GatewayRequestDetailSchema>;
export const BenchmarkSuiteSchema = z.object({
  id: z.string(),
  organization_id: z.string(),
  name: z.string(),
  description: z.string(),
  prompts_json: z.array(z.record(z.string(), z.unknown())),
  created_at: z.string(),
});

export const BenchmarkSummarySchema = z.object({
  provider: z.string(),
  model: z.string(),
  total_items: z.number(),
  succeeded_items: z.number(),
  error_rate: z.number(),
  avg_latency_ms: z.number(),
  p95_latency_ms: z.number(),
  total_tokens: z.number(),
  total_estimated_cost_micro_usd: z.number(),
  avg_score: z.number(),
  exact_match_accuracy: z.number().nullable(),
});

export const BenchmarkRunSchema = z.object({
  id: z.string(),
  suite_id: z.string(),
  status: z.string(),
  targets: z.array(FallbackTargetSchema),
  started_at: z.string().nullable(),
  completed_at: z.string().nullable(),
  created_at: z.string(),
  summaries: z.array(BenchmarkSummarySchema),
});

export type PlaygroundChatResponse = z.infer<typeof PlaygroundChatResponseSchema>;
export type BenchmarkRun = z.infer<typeof BenchmarkRunSchema>;
