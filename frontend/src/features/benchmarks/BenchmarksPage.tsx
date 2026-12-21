import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play, Plus } from "lucide-react";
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
import { formatLatency, formatMicroUsd, formatNumber } from "../../lib/format";
import {
  BenchmarkRunSchema,
  BenchmarkSuiteSchema,
  type BenchmarkRun,
} from "../../lib/schemas";

export function BenchmarksPage() {
  const { activeOrgId } = useAuth();
  const qc = useQueryClient();

  const [createOpen, setCreateOpen] = useState(false);
  const [name, setName] = useState("");
  const [prompt, setPrompt] = useState("What is the capital of France? One word.");
  const [expected, setExpected] = useState("Paris");
  const [targetsText, setTargetsText] = useState("mock:mock-gpt-4o-mini");
  const [lastRun, setLastRun] = useState<BenchmarkRun | null>(null);
  const [error, setError] = useState<string | null>(null);

  const suitesQuery = useQuery({
    queryKey: ["benchmark-suites", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(
        `/api/v1/orgs/${activeOrgId}/benchmarks/suites`,
        z.array(BenchmarkSuiteSchema),
      ),
  });

  const createSuiteMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/benchmarks/suites`, BenchmarkSuiteSchema, {
        method: "POST",
        body: {
          name: name.trim(),
          description: "Deterministic evaluation dataset",
          prompts: [
            {
              prompt_id: "p1",
              prompt: prompt.trim(),
              evaluator: "exact_match",
              expected_text: expected.trim(),
            },
          ],
        },
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["benchmark-suites", activeOrgId] });
      setCreateOpen(false);
      setName("");
      setError(null);
    },
    onError: (err) => setError((err as Error).message),
  });

  const runMutation = useMutation({
    mutationFn: (suiteId: string) => {
      const targets = targetsText
        .split(",")
        .map((s) => s.trim())
        .filter(Boolean)
        .map((item) => {
          const [provider, model] = item.split(":");
          return { provider: provider?.trim() ?? "", model: model?.trim() ?? "" };
        })
        .filter((t) => t.provider && t.model);

      return apiRequest(`/api/v1/orgs/${activeOrgId}/benchmarks/runs`, BenchmarkRunSchema, {
        method: "POST",
        body: { suite_id: suiteId, targets },
      });
    },
    onSuccess: (run) => {
      setLastRun(run);
      setError(null);
    },
    onError: (err) => setError((err as Error).message),
  });

  const handleCreate = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim().length < 2) {
      setError("Suite name must be at least 2 characters.");
      return;
    }
    createSuiteMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Benchmarks"
        description="Run identical deterministic evaluation suites across models and compare accuracy, cost, and latency."
        actions={
          <button
            type="button"
            className="btn-primary"
            disabled={!activeOrgId}
            onClick={() => setCreateOpen(true)}
          >
            <Plus className="h-4 w-4" />
            New suite
          </button>
        }
      />

      {error ? (
        <div role="alert" className="rounded-lg bg-rose-50 px-4 py-2 text-sm text-rose-700">
          {error}
        </div>
      ) : null}

      <div className="card p-4">
        <label htmlFor="bm-targets" className="label">
          Target Models (provider:model, comma-separated)
        </label>
        <input
          id="bm-targets"
          className="input font-mono text-xs"
          value={targetsText}
          onChange={(e) => setTargetsText(e.target.value)}
        />
      </div>

      {suitesQuery.isLoading ? <LoadingState message="Loading benchmark suites..." /> : null}
      {suitesQuery.isError ? (
        <ErrorState
          message={(suitesQuery.error as Error).message}
          onRetry={() => void suitesQuery.refetch()}
        />
      ) : null}

      {suitesQuery.data && suitesQuery.data.length === 0 ? (
        <EmptyState
          title="No benchmark suites yet"
          description="Create a deterministic dataset to compare providers side by side."
          action={
            <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}>
              Create suite
            </button>
          }
        />
      ) : null}

      {suitesQuery.data && suitesQuery.data.length > 0 ? (
        <div className="grid grid-cols-1 gap-4 md:grid-cols-2">
          {suitesQuery.data.map((suite) => (
            <div key={suite.id} className="card flex items-start justify-between gap-4 p-5">
              <div>
                <h2 className="text-base font-semibold text-slate-900">{suite.name}</h2>
                <p className="mt-1 text-xs text-slate-500">
                  {suite.prompts_json.length} prompt item(s)
                </p>
              </div>
              <button
                type="button"
                className="btn-secondary text-xs"
                disabled={runMutation.isPending}
                onClick={() => runMutation.mutate(suite.id)}
              >
                <Play className="h-3.5 w-3.5" />
                Run
              </button>
            </div>
          ))}
        </div>
      ) : null}

      {lastRun ? (
        <div className="card overflow-x-auto">
          <div className="flex items-center justify-between border-b border-slate-200 px-5 py-4">
            <h2 className="text-sm font-semibold text-slate-900">Latest Comparison Results</h2>
            <StatusBadge label={lastRun.status} tone="success" />
          </div>
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Provider / Model</th>
                <th className="px-4 py-3">Avg Score</th>
                <th className="px-4 py-3">Error Rate</th>
                <th className="px-4 py-3">Avg Latency</th>
                <th className="px-4 py-3">Tokens</th>
                <th className="px-4 py-3">Est. Cost</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {lastRun.summaries.map((s) => (
                <tr key={`${s.provider}:${s.model}`}>
                  <td className="px-4 py-3 font-mono text-xs text-slate-900">
                    {s.provider} / {s.model}
                  </td>
                  <td className="px-4 py-3 font-semibold">{(s.avg_score * 100).toFixed(1)}%</td>
                  <td className="px-4 py-3">{(s.error_rate * 100).toFixed(1)}%</td>
                  <td className="px-4 py-3">{formatLatency(s.avg_latency_ms)}</td>
                  <td className="px-4 py-3">{formatNumber(s.total_tokens)}</td>
                  <td className="px-4 py-3 font-mono text-xs">
                    {formatMicroUsd(s.total_estimated_cost_micro_usd)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <Modal title="Create benchmark suite" open={createOpen} onClose={() => setCreateOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-4">
          <div>
            <label htmlFor="bm-name" className="label">
              Suite Name
            </label>
            <input
              id="bm-name"
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Geography Exact Match"
              required
            />
          </div>
          <div>
            <label htmlFor="bm-prompt" className="label">
              Prompt
            </label>
            <textarea
              id="bm-prompt"
              rows={3}
              className="input"
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              required
            />
          </div>
          <div>
            <label htmlFor="bm-expected" className="label">
              Expected Exact-Match Output
            </label>
            <input
              id="bm-expected"
              className="input"
              value={expected}
              onChange={(e) => setExpected(e.target.value)}
              required
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className="btn-secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={createSuiteMutation.isPending}>
              {createSuiteMutation.isPending ? "Saving..." : "Create suite"}
            </button>
          </div>
        </form>
      </Modal>
    </div>
  );
}
