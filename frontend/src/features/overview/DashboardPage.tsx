import { useQuery } from "@tanstack/react-query";
import {
  Activity,
  CheckCircle2,
  Clock,
  Cpu,
  GitFork,
  Server,
  Wallet,
  XCircle,
} from "lucide-react";
import { Link } from "react-router-dom";
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useAuth } from "../../app/auth-context";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  StatCard,
} from "../../components/ui";
import { apiRequest } from "../../lib/api";
import { formatLatency, formatMicroUsd, formatNumber } from "../../lib/format";
import { UsageSummarySchema, UsageTimeseriesSchema } from "../../lib/schemas";

export function DashboardPage() {
  const { activeOrgId } = useAuth();

  const summaryQuery = useQuery({
    queryKey: ["usage-summary", activeOrgId, 30],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/usage/summary?days=30`, UsageSummarySchema),
  });

  const seriesQuery = useQuery({
    queryKey: ["usage-timeseries", activeOrgId, 14],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/usage/timeseries?days=14`, UsageTimeseriesSchema),
  });

  if (!activeOrgId) {
    return (
      <>
        <PageHeader title="Overview" description="Gateway performance, reliability, and spend." />
        <EmptyState
          title="No organization yet"
          description="Create an organization in Settings to generate API keys, set budgets, and route LLM traffic."
          action={
            <Link to="/settings" className="btn-primary">
              Create organization
            </Link>
          }
        />
      </>
    );
  }

  if (summaryQuery.isLoading) return <LoadingState message="Loading gateway metrics..." />;
  if (summaryQuery.isError) {
    return (
      <ErrorState
        message={(summaryQuery.error as Error).message}
        onRetry={() => void summaryQuery.refetch()}
      />
    );
  }

  const s = summaryQuery.data;
  if (!s) return null;

  return (
    <div>
      <PageHeader
        title="Overview"
        description="Live 30-day gateway metrics aggregated directly from PostgreSQL."
        actions={
          <Link to="/playground" className="btn-primary">
            Open Playground
          </Link>
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <StatCard
          label="Total Requests"
          value={formatNumber(s.total_requests)}
          icon={<Activity className="h-4 w-4" />}
        />
        <StatCard
          label="Successful"
          value={formatNumber(s.successful_requests)}
          icon={<CheckCircle2 className="h-4 w-4 text-emerald-600" />}
        />
        <StatCard
          label="Failed"
          value={formatNumber(s.failed_requests)}
          icon={<XCircle className="h-4 w-4 text-rose-500" />}
        />
        <StatCard
          label="Total Tokens"
          value={formatNumber(s.total_tokens)}
          subtext={`${formatNumber(s.prompt_tokens)} in / ${formatNumber(s.completion_tokens)} out`}
          icon={<Cpu className="h-4 w-4" />}
        />
        <StatCard
          label="Estimated Spend"
          value={formatMicroUsd(s.estimated_cost_micro_usd)}
          subtext="Rate-card estimate (USD)"
          icon={<Wallet className="h-4 w-4" />}
        />
        <StatCard
          label="Average Latency"
          value={formatLatency(s.avg_latency_ms)}
          icon={<Clock className="h-4 w-4" />}
        />
        <StatCard
          label="Provider Availability"
          value={`${s.providers_healthy} / ${s.providers_total}`}
          subtext="Healthy registered adapters"
          icon={<Server className="h-4 w-4" />}
        />
        <StatCard
          label="Fallback Frequency"
          value={`${s.fallback_rate_pct.toFixed(1)}%`}
          subtext={`${formatNumber(s.fallback_count)} fallback requests`}
          icon={<GitFork className="h-4 w-4" />}
        />
      </div>

      <div className="mt-6 grid grid-cols-1 gap-6 lg:grid-cols-2">
        <div className="card p-5">
          <h2 className="mb-4 text-sm font-semibold text-slate-900">Requests (Last 14 Days)</h2>
          {seriesQuery.data && seriesQuery.data.buckets.length > 0 ? (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <AreaChart data={seriesQuery.data.buckets}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Area
                    type="monotone"
                    dataKey="requests"
                    stroke="#4f46e5"
                    fill="#e0e7ff"
                    strokeWidth={2}
                  />
                </AreaChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="py-16 text-center text-sm text-slate-400">
              No requests recorded yet. Send a test prompt from the Playground.
            </p>
          )}
        </div>

        <div className="card p-5">
          <h2 className="mb-4 text-sm font-semibold text-slate-900">Requests by Provider</h2>
          {s.by_provider.length > 0 ? (
            <div className="h-64">
              <ResponsiveContainer width="100%" height="100%">
                <BarChart data={s.by_provider}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                  <XAxis dataKey="provider" tick={{ fontSize: 11 }} />
                  <YAxis allowDecimals={false} tick={{ fontSize: 11 }} />
                  <Tooltip />
                  <Bar dataKey="requests" fill="#4f46e5" radius={[6, 6, 0, 0]} />
                </BarChart>
              </ResponsiveContainer>
            </div>
          ) : (
            <p className="py-16 text-center text-sm text-slate-400">
              Provider breakdown appears automatically once traffic flows.
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
