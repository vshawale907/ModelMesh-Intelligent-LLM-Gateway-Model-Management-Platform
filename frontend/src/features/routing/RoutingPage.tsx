import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { z } from "zod";
import { useAuth } from "../../app/auth-context";
import {
  EmptyState,
  ErrorState,
  LoadingState,
  Modal,
  PageHeader,
  StatusBadge,
} from "../../components/ui";
import { apiRequest } from "../../lib/api";
import { RoutingPolicySchema } from "../../lib/schemas";

const STRATEGIES = [
  "auto",
  "explicit",
  "task_based",
  "cost_aware",
  "latency_aware",
  "health_aware",
] as const;

export function RoutingPage() {
  const { activeOrgId } = useAuth();
  const qc = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);
  const [name, setName] = useState("");
  const [alias, setAlias] = useState("default");
  const [strategy, setStrategy] = useState<string>("auto");
  const [fallbackText, setFallbackText] = useState("openai:gpt-4o-mini, gemini:gemini-2.0-flash, ollama:llama3.2");
  const [retries, setRetries] = useState(2);
  const [timeoutMs, setTimeoutMs] = useState(30000);
  const [isDefault, setIsDefault] = useState(true);
  const [formError, setFormError] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ["routing-policies", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(
        `/api/v1/orgs/${activeOrgId}/routing-policies`,
        z.array(RoutingPolicySchema),
      ),
  });

  const createMutation = useMutation({
    mutationFn: () => {
      const fallback_chain = fallbackText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean)
        .map((entry) => {
          const [provider, model] = entry.split(":");
          return { provider: provider?.trim() ?? "", model: model?.trim() ?? "" };
        })
        .filter((f) => f.provider && f.model);

      return apiRequest(`/api/v1/orgs/${activeOrgId}/routing-policies`, RoutingPolicySchema, {
        method: "POST",
        body: {
          name,
          alias,
          strategy,
          fallback_chain,
          retry_max_attempts: retries,
          timeout_ms: timeoutMs,
          is_default: isDefault,
        },
      });
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["routing-policies", activeOrgId] });
      setModalOpen(false);
      setName("");
      setFormError(null);
    },
    onError: (err) => setFormError((err as Error).message),
  });

  const deleteMutation = useMutation({
    mutationFn: (id: string) =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/routing-policies/${id}`, null, {
        method: "DELETE",
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["routing-policies", activeOrgId] }),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim().length < 2) {
      setFormError("Policy name must be at least 2 characters.");
      return;
    }
    createMutation.mutate();
  };

  return (
    <div>
      <PageHeader
        title="Routing Policies"
        description="Deterministic rule-based routing strategies, fallback chains, retry limits, and timeouts."
        actions={
          <button
            type="button"
            className="btn-primary"
            disabled={!activeOrgId}
            onClick={() => setModalOpen(true)}
          >
            <Plus className="h-4 w-4" />
            New policy
          </button>
        }
      />

      {query.isLoading ? <LoadingState message="Loading routing policies..." /> : null}
      {query.isError ? (
        <ErrorState message={(query.error as Error).message} onRetry={() => void query.refetch()} />
      ) : null}

      {query.data && query.data.length === 0 ? (
        <EmptyState
          title="No custom routing policies"
          description="Create a routing policy to define your fallback chain, retry budget, and selection strategy."
          action={
            <button type="button" className="btn-primary" onClick={() => setModalOpen(true)}>
              Create first policy
            </button>
          }
        />
      ) : null}

      {query.data && query.data.length > 0 ? (
        <div className="space-y-4">
          {query.data.map((policy) => (
            <div key={policy.id} className="card p-5">
              <div className="flex flex-wrap items-start justify-between gap-3">
                <div>
                  <div className="flex items-center gap-2">
                    <h2 className="text-base font-semibold text-slate-900">{policy.name}</h2>
                    {policy.is_default ? <StatusBadge label="Default" tone="info" /> : null}
                    <StatusBadge label={policy.strategy} tone="neutral" />
                  </div>
                  <p className="mt-0.5 font-mono text-xs text-slate-500">alias: {policy.alias}</p>
                </div>
                <button
                  type="button"
                  className="btn-danger"
                  disabled={deleteMutation.isPending}
                  onClick={() => deleteMutation.mutate(policy.id)}
                  aria-label={`Delete ${policy.name}`}
                >
                  <Trash2 className="h-4 w-4" />
                  Delete
                </button>
              </div>
              <div className="mt-4 flex flex-wrap gap-6 text-xs text-slate-600">
                <span>Max retries: {policy.retry_max_attempts}</span>
                <span>Timeout: {policy.timeout_ms} ms</span>
                <span>
                  Fallback chain:{" "}
                  {policy.fallback_chain.length > 0
                    ? policy.fallback_chain.map((f) => `${f.provider}:${f.model}`).join(" → ")
                    : "None"}
                </span>
              </div>
            </div>
          ))}
        </div>
      ) : null}

      <Modal title="Create routing policy" open={modalOpen} onClose={() => setModalOpen(false)}>
        <form onSubmit={handleSubmit} className="space-y-4">
          {formError ? (
            <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {formError}
            </p>
          ) : null}
          <div>
            <label htmlFor="rp-name" className="label">
              Name
            </label>
            <input
              id="rp-name"
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Production Resilient Default"
              required
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="rp-alias" className="label">
                Alias
              </label>
              <input
                id="rp-alias"
                className="input"
                value={alias}
                onChange={(e) => setAlias(e.target.value)}
                required
              />
            </div>
            <div>
              <label htmlFor="rp-strategy" className="label">
                Strategy
              </label>
              <select
                id="rp-strategy"
                className="input"
                value={strategy}
                onChange={(e) => setStrategy(e.target.value)}
              >
                {STRATEGIES.map((s) => (
                  <option key={s} value={s}>
                    {s}
                  </option>
                ))}
              </select>
            </div>
          </div>
          <div>
            <label htmlFor="rp-fallback" className="label">
              Fallback Chain (provider:model, comma-separated)
            </label>
            <input
              id="rp-fallback"
              className="input font-mono text-xs"
              value={fallbackText}
              onChange={(e) => setFallbackText(e.target.value)}
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="rp-retries" className="label">
                Max Retries
              </label>
              <input
                id="rp-retries"
                type="number"
                min={0}
                max={5}
                className="input"
                value={retries}
                onChange={(e) => setRetries(Number(e.target.value))}
              />
            </div>
            <div>
              <label htmlFor="rp-timeout" className="label">
                Timeout (ms)
              </label>
              <input
                id="rp-timeout"
                type="number"
                min={500}
                max={300000}
                className="input"
                value={timeoutMs}
                onChange={(e) => setTimeoutMs(Number(e.target.value))}
              />
            </div>
          </div>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={isDefault}
              onChange={(e) => setIsDefault(e.target.checked)}
            />
            Set as default policy for this organization
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={createMutation.isPending}>
              {createMutation.isPending ? "Saving..." : "Create policy"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
