import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { Link } from "react-router-dom";
import { useAuth } from "../../app/auth-context";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  StatusBadge,
} from "../../components/ui";
import { apiRequest } from "../../lib/api";
import { formatDateTime, formatLatency, formatMicroUsd, formatNumber } from "../../lib/format";
import { GatewayRequestListSchema } from "../../lib/schemas";

export function RequestsPage() {
  const { activeOrgId } = useAuth();
  const [statusFilter, setStatusFilter] = useState("");
  const [fallbackOnly, setFallbackOnly] = useState(false);

  const params = new URLSearchParams({ limit: "25", offset: "0" });
  if (statusFilter) params.set("status", statusFilter);
  if (fallbackOnly) params.set("fallback_only", "true");

  const query = useQuery({
    queryKey: ["requests", activeOrgId, statusFilter, fallbackOnly],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(
        `/api/v1/orgs/${activeOrgId}/logs/requests?${params.toString()}`,
        GatewayRequestListSchema,
      ),
  });

  return (
    <div>
      <PageHeader
        title="Request History"
        description="Inspect gateway requests, fallback usage, token counts, latency, and estimated cost."
        actions={
          <div className="flex flex-wrap items-center gap-3">
            <select
              aria-label="Filter by status"
              className="input w-36"
              value={statusFilter}
              onChange={(e) => setStatusFilter(e.target.value)}
            >
              <option value="">All statuses</option>
              <option value="succeeded">Succeeded</option>
              <option value="failed">Failed</option>
              <option value="rejected">Rejected</option>
            </select>
            <label className="flex items-center gap-1.5 text-xs font-medium text-slate-600">
              <input
                type="checkbox"
                checked={fallbackOnly}
                onChange={(e) => setFallbackOnly(e.target.checked)}
              />
              Fallback only
            </label>
          </div>
        }
      />

      {query.isLoading ? <LoadingState message="Loading request history..." /> : null}
      {query.isError ? (
        <ErrorState message={(query.error as Error).message} onRetry={() => void query.refetch()} />
      ) : null}

      {query.data && query.data.items.length === 0 ? (
        <EmptyState
          title="No requests logged yet"
          description="Submit a prompt in the Playground to inspect live request logs and provider attempts."
          action={
            <Link to="/playground" className="btn-primary">
              Go to Playground
            </Link>
          }
        />
      ) : null}

      {query.data && query.data.items.length > 0 ? (
        <div className="card overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Request ID</th>
                <th className="px-4 py-3">Provider / Model</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Attempts</th>
                <th className="px-4 py-3">Tokens</th>
                <th className="px-4 py-3">Cost</th>
                <th className="px-4 py-3">Latency</th>
                <th className="px-4 py-3">Time</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {query.data.items.map((r) => (
                <tr key={r.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3 font-mono text-xs">
                    <Link
                      to={`/requests/${encodeURIComponent(r.request_id)}`}
                      className="text-indigo-600 hover:underline"
                    >
                      {r.request_id}
                    </Link>
                  </td>
                  <td className="px-4 py-3 text-xs">
                    <div className="font-medium text-slate-800">{r.final_provider ?? "—"}</div>
                    <div className="font-mono text-slate-500">
                      {r.final_model ?? r.requested_model}
                    </div>
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-1">
                      <StatusBadge
                        label={r.status}
                        tone={r.status === "succeeded" ? "success" : "danger"}
                      />
                      {r.fallback_used ? <StatusBadge label="fallback" tone="warning" /> : null}
                    </div>
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-700">{r.attempt_count}</td>
                  <td className="px-4 py-3 text-xs text-slate-700">
                    {formatNumber(r.prompt_tokens + r.completion_tokens)}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-700">
                    {formatMicroUsd(r.cost_micro_usd)}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-700">
                    {formatLatency(r.latency_ms)}
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {formatDateTime(r.created_at)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
