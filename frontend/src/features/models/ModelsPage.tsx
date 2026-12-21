import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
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
import { formatMicroUsd, formatNumber } from "../../lib/format";
import { ModelSchema } from "../../lib/schemas";

export function ModelsPage() {
  const { user } = useAuth();
  const qc = useQueryClient();

  const query = useQuery({
    queryKey: ["models"],
    queryFn: () => apiRequest("/api/v1/models", z.array(ModelSchema)),
  });

  const toggleMutation = useMutation({
    mutationFn: ({ id, isEnabled }: { id: string; isEnabled: boolean }) =>
      apiRequest(`/api/v1/models/${id}`, ModelSchema, {
        method: "PATCH",
        body: { is_enabled: isEnabled },
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["models"] }),
  });

  return (
    <div>
      <PageHeader
        title="Models"
        description="Catalog models with context limits, capabilities, and integer micro-USD pricing per 1k tokens."
      />

      {query.isLoading ? <LoadingState message="Loading model catalog..." /> : null}
      {query.isError ? (
        <ErrorState message={(query.error as Error).message} onRetry={() => void query.refetch()} />
      ) : null}

      {query.data && query.data.length === 0 ? (
        <EmptyState
          title="No models available"
          description="Seed the default provider and model catalog from the backend CLI."
        />
      ) : null}

      {query.data && query.data.length > 0 ? (
        <div className="card overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Model</th>
                <th className="px-4 py-3">Provider</th>
                <th className="px-4 py-3">Context</th>
                <th className="px-4 py-3">Input / 1k</th>
                <th className="px-4 py-3">Output / 1k</th>
                <th className="px-4 py-3">Status</th>
                {user?.is_platform_admin ? <th className="px-4 py-3 text-right">Action</th> : null}
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {query.data.map((m) => (
                <tr key={m.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3">
                    <div className="font-medium text-slate-900">{m.display_name}</div>
                    <div className="font-mono text-xs text-slate-500">{m.model_key}</div>
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge label={m.provider_slug} tone="info" />
                  </td>
                  <td className="px-4 py-3 text-slate-700">{formatNumber(m.context_window)}</td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-700">
                    {formatMicroUsd(m.input_cost_micro_usd_per_1k)}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-700">
                    {formatMicroUsd(m.output_cost_micro_usd_per_1k)}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge
                      label={m.is_enabled ? "Enabled" : "Disabled"}
                      tone={m.is_enabled ? "success" : "neutral"}
                    />
                  </td>
                  {user?.is_platform_admin ? (
                    <td className="px-4 py-3 text-right">
                      <button
                        type="button"
                        className="btn-secondary text-xs"
                        disabled={toggleMutation.isPending}
                        onClick={() =>
                          toggleMutation.mutate({ id: m.id, isEnabled: !m.is_enabled })
                        }
                      >
                        {m.is_enabled ? "Disable" : "Enable"}
                      </button>
                    </td>
                  ) : null}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}
    </div>
  );
}
