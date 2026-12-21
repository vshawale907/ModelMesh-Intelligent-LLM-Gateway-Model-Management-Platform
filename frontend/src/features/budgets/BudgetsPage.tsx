import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus } from "lucide-react";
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
import { formatMicroUsd, formatUsdToMicro } from "../../lib/format";
import { BudgetSchema } from "../../lib/schemas";

export function BudgetsPage() {
  const { activeOrgId } = useAuth();
  const qc = useQueryClient();
  const [modalOpen, setModalOpen] = useState(false);
  const [period, setPeriod] = useState<"daily" | "monthly">("monthly");
  const [limitUsd, setLimitUsd] = useState("25.00");
  const [hardLimit, setHardLimit] = useState(true);
  const [alertPct, setAlertPct] = useState(80);
  const [formError, setFormError] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ["budgets", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/budgets`, z.array(BudgetSchema)),
  });

  const createMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/budgets`, BudgetSchema, {
        method: "POST",
        body: {
          period,
          limit_micro_usd: formatUsdToMicro(limitUsd),
          hard_limit: hardLimit,
          alert_threshold_pct: alertPct,
        },
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["budgets", activeOrgId] });
      setModalOpen(false);
      setFormError(null);
    },
    onError: (err) => setFormError((err as Error).message),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    const micro = formatUsdToMicro(limitUsd);
    if (micro <= 0) {
      setFormError("Budget limit must be greater than $0.00.");
      return;
    }
    createMutation.mutate();
  };

  return (
    <div>
      <PageHeader
        title="Budgets"
        description="Atomic daily and monthly spend limits with two-phase reservation and reconciliation."
        actions={
          <button
            type="button"
            className="btn-primary"
            disabled={!activeOrgId}
            onClick={() => setModalOpen(true)}
          >
            <Plus className="h-4 w-4" />
            New budget
          </button>
        }
      />

      {query.isLoading ? <LoadingState message="Loading budgets..." /> : null}
      {query.isError ? (
        <ErrorState message={(query.error as Error).message} onRetry={() => void query.refetch()} />
      ) : null}

      {query.data && query.data.length === 0 ? (
        <EmptyState
          title="No budgets configured"
          description="Set a hard daily or monthly USD cap to protect against unexpected LLM spend."
          action={
            <button type="button" className="btn-primary" onClick={() => setModalOpen(true)}>
              Create budget
            </button>
          }
        />
      ) : null}

      {query.data && query.data.length > 0 ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {query.data.map((b) => {
            const committed = b.spent_micro_usd + b.reserved_micro_usd;
            const pct =
              b.limit_micro_usd > 0
                ? Math.min(100, Math.round((committed / b.limit_micro_usd) * 100))
                : 0;
            const overAlert = pct >= b.alert_threshold_pct;
            return (
              <div key={b.id} className="card p-5">
                <div className="flex items-center justify-between">
                  <div>
                    <h2 className="text-base font-semibold capitalize text-slate-900">
                      {b.user_id ? "User" : "Organization"} {b.period} budget
                    </h2>
                    <p className="text-xs text-slate-500">
                      Alert at {b.alert_threshold_pct}%
                    </p>
                  </div>
                  <StatusBadge
                    label={b.hard_limit ? "Hard limit" : "Soft limit"}
                    tone={b.hard_limit ? "warning" : "info"}
                  />
                </div>

                <div className="mt-4 flex items-baseline justify-between text-sm">
                  <span className="font-semibold text-slate-900">
                    {formatMicroUsd(b.spent_micro_usd)} spent
                  </span>
                  <span className="text-xs text-slate-500">
                    of {formatMicroUsd(b.limit_micro_usd)}
                  </span>
                </div>

                <div className="mt-2 h-2.5 w-full overflow-hidden rounded-full bg-slate-100">
                  <div
                    className={`h-full rounded-full transition-all ${
                      overAlert ? "bg-rose-500" : "bg-indigo-600"
                    }`}
                    style={{ width: `${pct}%` }}
                  />
                </div>

                <div className="mt-3 flex justify-between text-xs text-slate-500">
                  <span>Reserved: {formatMicroUsd(b.reserved_micro_usd)}</span>
                  <span>{pct}% utilized</span>
                </div>
              </div>
            );
          })}
        </div>
      ) : null}

      <Modal title="Configure budget" open={modalOpen} onClose={() => setModalOpen(false)}>
        <form onSubmit={handleSubmit} className="space-y-4">
          {formError ? (
            <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {formError}
            </p>
          ) : null}
          <div>
            <label htmlFor="budget-period" className="label">
              Period
            </label>
            <select
              id="budget-period"
              className="input"
              value={period}
              onChange={(e) => setPeriod(e.target.value as "daily" | "monthly")}
            >
              <option value="daily">Daily</option>
              <option value="monthly">Monthly</option>
            </select>
          </div>
          <div>
            <label htmlFor="budget-limit" className="label">
              Limit (USD)
            </label>
            <input
              id="budget-limit"
              type="number"
              step="0.01"
              min="0.01"
              className="input"
              value={limitUsd}
              onChange={(e) => setLimitUsd(e.target.value)}
              required
            />
          </div>
          <div>
            <label htmlFor="budget-alert" className="label">
              Alert Threshold (%)
            </label>
            <input
              id="budget-alert"
              type="number"
              min={0}
              max={100}
              className="input"
              value={alertPct}
              onChange={(e) => setAlertPct(Number(e.target.value))}
            />
          </div>
          <label className="flex items-center gap-2 text-sm text-slate-700">
            <input
              type="checkbox"
              checked={hardLimit}
              onChange={(e) => setHardLimit(e.target.checked)}
            />
            Enforce hard limit (block requests when exhausted)
          </label>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className="btn-secondary" onClick={() => setModalOpen(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={createMutation.isPending}>
              {createMutation.isPending ? "Saving..." : "Save budget"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
