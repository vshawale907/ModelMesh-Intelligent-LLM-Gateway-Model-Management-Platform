import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { RefreshCw } from "lucide-react";
import { z } from "zod";
import { useAuth } from "../../app/auth-context";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  PageHeader,
  StatusBadge,
} from "../../components/ui";
import { apiRequest } from "../../lib/api";
import { formatLatency } from "../../lib/format";
import { ProviderSchema } from "../../lib/schemas";

export function ProvidersPage() {
  const { user } = useAuth();
  const qc = useQueryClient();

  const query = useQuery({
    queryKey: ["providers"],
    queryFn: () => apiRequest("/api/v1/providers", z.array(ProviderSchema)),
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, isEnabled }: { id: string; isEnabled: boolean }) =>
      apiRequest(`/api/v1/providers/${id}`, ProviderSchema, {
        method: "PATCH",
        body: { is_enabled: isEnabled },
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["providers"] }),
  });

  return (
    <div>
      <PageHeader
        title="Providers"
        description="Registered LLM provider adapters, live health probes, and capability flags. Credentials stay strictly server-side."
        actions={
          <button type="button" onClick={() => void query.refetch()} className="btn-secondary">
            <RefreshCw className="h-4 w-4" />
            Refresh health
          </button>
        }
      />

      {query.isLoading ? <LoadingState message="Checking provider health..." /> : null}
      {query.isError ? (
        <ErrorState message={(query.error as Error).message} onRetry={() => void query.refetch()} />
      ) : null}

      {query.data && query.data.length === 0 ? (
        <EmptyState
          title="No providers registered"
          description="Run the backend catalog seed CLI to populate default providers."
        />
      ) : null}

      {query.data && query.data.length > 0 ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {query.data.map((p) => (
            <div key={p.id} className="card p-5">
              <div className="flex items-start justify-between gap-3">
                <div>
                  <h2 className="text-base font-semibold text-slate-900">{p.display_name}</h2>
                  <p className="font-mono text-xs text-slate-500">{p.slug}</p>
                </div>
                <StatusBadge
                  label={p.healthy ? "Healthy" : p.health_detail}
                  tone={p.healthy ? "success" : "danger"}
                />
              </div>

              <dl className="mt-4 grid grid-cols-2 gap-3 text-xs">
                <div>
                  <dt className="text-slate-400">Endpoint</dt>
                  <dd className="truncate font-mono text-slate-700">{p.base_url}</dd>
                </div>
                <div>
                  <dt className="text-slate-400">Probe Latency</dt>
                  <dd className="font-medium text-slate-700">{formatLatency(p.latency_ms)}</dd>
                </div>
              </dl>

              <div className="mt-4 flex flex-wrap gap-1.5">
                {Object.entries(p.capabilities)
                  .filter(([, supported]) => supported)
                  .map(([cap]) => (
                    <StatusBadge key={cap} label={cap} tone="info" />
                  ))}
              </div>

              <div className="mt-4 flex items-center justify-between border-t border-slate-100 pt-3">
                <StatusBadge
                  label={p.is_enabled ? "Enabled" : "Disabled"}
                  tone={p.is_enabled ? "success" : "neutral"}
                />
                {user?.is_platform_admin ? (
                  <button
                    type="button"
                    className="btn-secondary text-xs"
                    disabled={toggleMutation.isPending}
                    onClick={() =>
                      toggleMutation.mutate({ id: p.id, isEnabled: !p.is_enabled })
                    }
                  >
                    {p.is_enabled ? "Disable" : "Enable"}
                  </button>
                ) : (
                  <span className="text-xs text-slate-400">Read-only (admin toggle)</span>
                )}
              </div>
            </div>
          ))}
        </div>
      ) : null}
    </div>
  );
}
