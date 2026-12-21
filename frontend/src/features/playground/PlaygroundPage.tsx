import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Play } from "lucide-react";
import { Link } from "react-router-dom";
import { z } from "zod";
import { useAuth } from "../../app/auth-context";
import { PageHeader, StatusBadge } from "../../components/ui";
import { apiRequest } from "../../lib/api";
import { formatLatency, formatMicroUsd, formatNumber } from "../../lib/format";
import {
  ModelSchema,
  PlaygroundChatResponseSchema,
  type PlaygroundChatResponse,
} from "../../lib/schemas";

export function PlaygroundPage() {
  const { activeOrgId } = useAuth();
  const qc = useQueryClient();

  const [mode, setMode] = useState<"auto" | "explicit">("auto");
  const [selectedModel, setSelectedModel] = useState("");
  const [systemPrompt, setSystemPrompt] = useState("You are a concise, helpful engineering assistant.");
  const [prompt, setPrompt] = useState("");
  const [temperature, setTemperature] = useState(0.7);
  const [maxTokens, setMaxTokens] = useState(256);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<PlaygroundChatResponse | null>(null);

  const modelsQuery = useQuery({
    queryKey: ["models"],
    queryFn: () => apiRequest("/api/v1/models", z.array(ModelSchema)),
  });

  const runMutation = useMutation({
    mutationFn: () => {
      const [provider, model] = selectedModel.split("::");
      return apiRequest(
        `/api/v1/orgs/${activeOrgId}/playground/chat`,
        PlaygroundChatResponseSchema,
        {
          method: "POST",
          body: {
            mode,
            provider: mode === "explicit" ? provider : null,
            model: mode === "explicit" ? model : null,
            system_prompt: systemPrompt || null,
            prompt,
            temperature,
            max_tokens: maxTokens,
          },
        },
      );
    },
    onSuccess: (data) => {
      setResult(data);
      setError(null);
      void qc.invalidateQueries({ queryKey: ["usage-summary", activeOrgId] });
      void qc.invalidateQueries({ queryKey: ["usage-timeseries", activeOrgId] });
      void qc.invalidateQueries({ queryKey: ["requests", activeOrgId] });
      void qc.invalidateQueries({ queryKey: ["budgets", activeOrgId] });
    },
    onError: (err) => setError((err as Error).message),
  });

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    setError(null);
    if (!prompt.trim()) {
      setError("Enter a prompt before submitting.");
      return;
    }
    if (mode === "explicit" && !selectedModel) {
      setError("Select a specific provider/model or switch to Automatic routing.");
      return;
    }
    runMutation.mutate();
  };

  return (
    <div>
      <PageHeader
        title="Developer Playground"
        description="Submit real requests through ModelMesh routing, budget reservations, and attempt logging."
      />

      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        <form onSubmit={handleSubmit} className="card space-y-4 p-5">
          {error ? (
            <div role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {error}
            </div>
          ) : null}

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="pg-mode" className="label">
                Routing Mode
              </label>
              <select
                id="pg-mode"
                className="input"
                value={mode}
                onChange={(e) => setMode(e.target.value as "auto" | "explicit")}
              >
                <option value="auto">Automatic routing</option>
                <option value="explicit">Explicit model</option>
              </select>
            </div>
            <div>
              <label htmlFor="pg-model" className="label">
                Model
              </label>
              <select
                id="pg-model"
                className="input"
                disabled={mode !== "explicit"}
                value={selectedModel}
                onChange={(e) => setSelectedModel(e.target.value)}
              >
                <option value="">Choose model...</option>
                {modelsQuery.data?.map((m) => (
                  <option key={m.id} value={`${m.provider_slug}::${m.model_key}`}>
                    {m.provider_slug} / {m.model_key}
                  </option>
                ))}
              </select>
            </div>
          </div>

          <div>
            <label htmlFor="pg-system" className="label">
              System Prompt (optional)
            </label>
            <textarea
              id="pg-system"
              rows={2}
              className="input"
              value={systemPrompt}
              onChange={(e) => setSystemPrompt(e.target.value)}
            />
          </div>

          <div>
            <label htmlFor="pg-prompt" className="label">
              User Prompt
            </label>
            <textarea
              id="pg-prompt"
              rows={5}
              className="input"
              placeholder="Ask ModelMesh to summarize, explain, or write code..."
              value={prompt}
              onChange={(e) => setPrompt(e.target.value)}
              required
            />
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label htmlFor="pg-temp" className="label">
                Temperature ({temperature})
              </label>
              <input
                id="pg-temp"
                type="range"
                min={0}
                max={2}
                step={0.1}
                className="w-full"
                value={temperature}
                onChange={(e) => setTemperature(Number(e.target.value))}
              />
            </div>
            <div>
              <label htmlFor="pg-tokens" className="label">
                Max Tokens
              </label>
              <input
                id="pg-tokens"
                type="number"
                min={1}
                max={4096}
                className="input"
                value={maxTokens}
                onChange={(e) => setMaxTokens(Number(e.target.value))}
              />
            </div>
          </div>

          <button
            type="submit"
            disabled={!activeOrgId || runMutation.isPending}
            className="btn-primary w-full"
          >
            <Play className="h-4 w-4" />
            {runMutation.isPending ? "Running request..." : "Run completion"}
          </button>
        </form>

        <div className="card flex flex-col p-5">
          <h2 className="mb-3 text-sm font-semibold text-slate-900">Response &amp; Telemetry</h2>
          {!result ? (
            <p className="py-16 text-center text-sm text-slate-400">
              Submit a prompt to inspect the provider used, token usage, estimated cost, and
              fallback attempts.
            </p>
          ) : (
            <div className="space-y-4">
              <div className="flex flex-wrap items-center gap-2">
                <StatusBadge label={`${result.provider} / ${result.model}`} tone="info" />
                {result.fallback_used ? (
                  <StatusBadge label="Fallback used" tone="warning" />
                ) : (
                  <StatusBadge label="Primary succeeded" tone="success" />
                )}
              </div>

              <div className="whitespace-pre-wrap rounded-lg border border-slate-200 bg-slate-50 p-4 text-sm text-slate-800">
                {result.content}
              </div>

              <dl className="grid grid-cols-2 gap-3 text-xs sm:grid-cols-4">
                <div>
                  <dt className="text-slate-400">Tokens</dt>
                  <dd className="font-semibold text-slate-900">
                    {formatNumber(result.total_tokens)}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-400">Est. Cost</dt>
                  <dd className="font-mono font-semibold text-slate-900">
                    {formatMicroUsd(result.estimated_cost_micro_usd)}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-400">Latency</dt>
                  <dd className="font-semibold text-slate-900">
                    {formatLatency(result.latency_ms)}
                  </dd>
                </div>
                <div>
                  <dt className="text-slate-400">Attempts</dt>
                  <dd className="font-semibold text-slate-900">{result.attempts.length}</dd>
                </div>
              </dl>

              <div>
                <h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Attempt Trace
                </h3>
                <ul className="space-y-1.5 text-xs">
                  {result.attempts.map((a) => (
                    <li
                      key={a.attempt_number}
                      className="flex items-center justify-between rounded border border-slate-200 px-3 py-1.5"
                    >
                      <span>
                        #{a.attempt_number} {a.provider}:{a.model}{" "}
                        {a.is_fallback ? "(fallback)" : a.is_retry ? "(retry)" : ""}
                      </span>
                      <StatusBadge
                        label={a.outcome}
                        tone={a.outcome === "success" ? "success" : "danger"}
                      />
                    </li>
                  ))}
                </ul>
              </div>

              <Link
                to={`/requests/${encodeURIComponent(result.request_id)}`}
                className="inline-block text-xs font-medium text-indigo-600 hover:underline"
              >
                Open full request detail →
              </Link>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
