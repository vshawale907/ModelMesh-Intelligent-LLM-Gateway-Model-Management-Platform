import { useQuery } from "@tanstack/react-query";
import { ArrowLeft } from "lucide-react";
import { Link, useParams } from "react-router-dom";
import { useAuth } from "../../app/auth-context";
import {
  ErrorState,
  LoadingState,
  PageHeader,
  StatCard,
  StatusBadge,
} from "../../components/ui";
import { apiRequest } from "../../lib/api";
import { formatDateTime, formatLatency, formatMicroUsd, formatNumber } from "../../lib/format";
import { GatewayRequestDetailSchema } from "../../lib/schemas";

export function RequestDetailPage() {
  const { activeOrgId } = useAuth();
  const { requestId } = useParams<{ requestId: string }>();

  const query = useQuery({
    queryKey: ["request-detail", activeOrgId, requestId],
    enabled: Boolean(activeOrgId && requestId),
    queryFn: () =>
      apiRequest(
        `/api/v1/orgs/${activeOrgId}/logs/requests/${encodeURIComponent(requestId ?? "")}`,
        GatewayRequestDetailSchema,
      ),
  });

  if (query.isLoading) return <LoadingState message="Loading request trace..." />;
  if (query.isError) {
    return (
      <ErrorState message={(query.error as Error).message} onRetry={() => void query.refetch()} />
    );
  }
  const req = query.data;
  if (!req) return null;

  return (
    <div>
      <Link
        to="/requests"
        className="mb-4 inline-flex items-center gap-1.5 text-sm font-medium text-indigo-600 hover:underline"
      >
        <ArrowLeft className="h-4 w-4" />
        Back to Request History
      </Link>

      <PageHeader
        title={req.request_id}
        description={`Recorded ${formatDateTime(req.created_at)} • Requested: ${req.requested_model}`}
        actions={
          <div className="flex items-center gap-2">
            <StatusBadge
              label={req.status}
              tone={req.status === "succeeded" ? "success" : "danger"}
            />
            {req.fallback_used ? <StatusBadge label="Fallback used" tone="warning" /> : null}
          </div>
        }
      />

      <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <StatCard
          label="Final Provider / Model"
          value={req.final_provider ?? "—"}
          subtext={req.final_model ?? "None succeeded"}
        />
        <StatCard
          label="Tokens"
          value={formatNumber(req.prompt_tokens + req.completion_tokens)}
          subtext={`${req.prompt_tokens} in / ${req.completion_tokens} out`}
        />
        <StatCard label="Estimated Cost" value={formatMicroUsd(req.cost_micro_usd)} />
        <StatCard label="Total Latency" value={formatLatency(req.latency_ms)} />
      </div>

      <div className="card mt-6 p-5">
        <h2 className="mb-4 text-sm font-semibold text-slate-900">
          Provider Attempt Timeline ({req.attempts.length})
        </h2>
        <ol className="space-y-3">
          {req.attempts.map((a) => (
            <li
              key={a.id}
              className="flex flex-col gap-2 rounded-lg border border-slate-200 bg-slate-50/70 p-4 sm:flex-row sm:items-center sm:justify-between"
            >
              <div>
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-mono text-xs font-semibold text-slate-500">
                    #{a.attempt_number}
                  </span>
                  <span className="font-semibold text-slate-900">{a.provider_slug}</span>
                  <span className="font-mono text-xs text-slate-600">{a.model_key}</span>
                  <StatusBadge
                    label={a.outcome}
                    tone={a.outcome === "success" ? "success" : "danger"}
                  />
                  {a.is_retry ? <StatusBadge label="retry" tone="info" /> : null}
                  {a.is_fallback ? <StatusBadge label="fallback" tone="warning" /> : null}
                </div>
                {a.error_message_safe ? (
                  <p className="mt-1 text-xs text-rose-700">{a.error_message_safe}</p>
                ) : null}
              </div>
              <div className="text-right text-xs text-slate-600">
                <div>{formatLatency(a.latency_ms)}</div>
                {a.http_status ? <div className="font-mono">HTTP {a.http_status}</div> : null}
              </div>
            </li>
          ))}
        </ol>
      </div>
    </div>
  );
}
