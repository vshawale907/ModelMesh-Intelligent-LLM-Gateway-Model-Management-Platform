import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import {
  Bar,
  BarChart,
  CartesianGrid,
  Line,
  LineChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from "recharts";
import { useAuth } from "../../app/auth-context";
import { EmptyState, ErrorState, LoadingState, PageHeader } from "../../components/ui";
import { apiRequest } from "../../lib/api";
import { formatMicroUsd, formatNumber } from "../../lib/format";
import { UsageSummarySchema, UsageTimeseriesSchema } from "../../lib/schemas";

export function UsagePage() {
  const { activeOrgId } = useAuth();
  const [days, setDays] = useState(30);

  const summaryQuery = useQuery({
    queryKey: ["usage-summary", activeOrgId, days],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/usage/summary?days=${days}`, UsageSummarySchema),
  });

  const seriesQuery = useQuery({
    queryKey: ["usage-timeseries", activeOrgId, days],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(
        `/api/v1/orgs/${activeOrgId}/usage/timeseries?days=${days}`,
        UsageTimeseriesSchema,
      ),
  });

  const chartData =
    seriesQuery.data?.buckets.map((b) => ({
      ...b,
      costUsd: Number((b.cost_micro_usd / 1_000_000).toFixed(6)),
    })) ?? [];

  return (
    <div>
      <PageHeader
        title="Usage Analytics"
        description="Token consumption, estimated cost, and model breakdown computed directly from gateway logs."
        actions={
          <select
            aria-label="Date range"
            className="input w-36"
            value={days}
            onChange={(e) => setDays(Number(e.target.value))}
          >
            <option value={7}>Last 7 days</option>
            <option value={14}>Last 14 days</option>
            <option value={30}>Last 30 days</option>
            <option value={90}>Last 90 days</option>
          </select>
        }
      />

      {summaryQuery.isLoading || seriesQuery.isLoading ? (
        <LoadingState message="Aggregating usage analytics..." />
      ) : null}
      {summaryQuery.isError ? (
        <ErrorState
          message={(summaryQuery.error as Error).message}
          onRetry={() => void summaryQuery.refetch()}
        />
      ) : null}

      {summaryQuery.data && summaryQuery.data.total_requests === 0 ? (
        <EmptyState
          title="No usage recorded in this window"
          description="Send a request from the Playground or via the gateway API to populate token and cost charts."
        />
      ) : null}

      {summaryQuery.data && summaryQuery.data.total_requests > 0 ? (
        <div className="space-y-6">
          <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
            <div className="card p-5">
              <h2 className="mb-4 text-sm font-semibold text-slate-900">Token Consumption</h2>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <BarChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Bar dataKey="tokens" fill="#0ea5e9" radius={[6, 6, 0, 0]} />
                  </BarChart>
                </ResponsiveContainer>
              </div>
            </div>

            <div className="card p-5">
              <h2 className="mb-4 text-sm font-semibold text-slate-900">
                Estimated Cost (USD)
              </h2>
              <div className="h-64">
                <ResponsiveContainer width="100%" height="100%">
                  <LineChart data={chartData}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#e2e8f0" />
                    <XAxis dataKey="date" tick={{ fontSize: 11 }} />
                    <YAxis tick={{ fontSize: 11 }} />
                    <Tooltip />
                    <Line
                      type="monotone"
                      dataKey="costUsd"
                      stroke="#4f46e5"
                      strokeWidth={2}
                      dot={{ r: 3 }}
                    />
                  </LineChart>
                </ResponsiveContainer>
              </div>
            </div>
          </div>

          <div className="card overflow-x-auto">
            <div className="border-b border-slate-200 px-5 py-4">
              <h2 className="text-sm font-semibold text-slate-900">Breakdown by Model</h2>
            </div>
            <table className="min-w-full divide-y divide-slate-200 text-sm">
              <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
                <tr>
                  <th className="px-4 py-3">Model</th>
                  <th className="px-4 py-3">Requests</th>
                  <th className="px-4 py-3">Tokens</th>
                  <th className="px-4 py-3">Estimated Cost</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {summaryQuery.data.by_model.map((m) => (
                  <tr key={m.model}>
                    <td className="px-4 py-3 font-mono text-xs text-slate-800">{m.model}</td>
                    <td className="px-4 py-3">{formatNumber(m.requests)}</td>
                    <td className="px-4 py-3">{formatNumber(m.tokens)}</td>
                    <td className="px-4 py-3 font-mono text-xs">
                      {formatMicroUsd(m.cost_micro_usd)}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      ) : null}
    </div>
  );
}
