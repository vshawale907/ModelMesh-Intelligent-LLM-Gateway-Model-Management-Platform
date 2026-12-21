import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Check, Copy, Plus, RefreshCw, ShieldAlert } from "lucide-react";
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
import { formatDateTime } from "../../lib/format";
import { ApiKeyCreatedSchema, ApiKeySchema } from "../../lib/schemas";

export function ApiKeysPage() {
  const { activeOrgId } = useAuth();
  const qc = useQueryClient();
  const [createOpen, setCreateOpen] = useState(false);
  const [revealedKey, setRevealedKey] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);

  const [name, setName] = useState("");
  const [allowedModelsText, setAllowedModelsText] = useState("");
  const [rpmOverride, setRpmOverride] = useState("");
  const [formError, setFormError] = useState<string | null>(null);

  const query = useQuery({
    queryKey: ["api-keys", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/api-keys`, z.array(ApiKeySchema)),
  });

  const createMutation = useMutation({
    mutationFn: () => {
      const allowed_models = allowedModelsText
        .split(",")
        .map((m) => m.trim())
        .filter(Boolean);
      return apiRequest(`/api/v1/orgs/${activeOrgId}/api-keys`, ApiKeyCreatedSchema, {
        method: "POST",
        body: {
          name: name.trim(),
          scopes: ["chat:completions", "models:read"],
          allowed_models: allowed_models.length > 0 ? allowed_models : null,
          rate_limit_rpm_override: rpmOverride ? Number(rpmOverride) : null,
        },
      });
    },
    onSuccess: (created) => {
      void qc.invalidateQueries({ queryKey: ["api-keys", activeOrgId] });
      setCreateOpen(false);
      setName("");
      setAllowedModelsText("");
      setRpmOverride("");
      setFormError(null);
      setCopied(false);
      setRevealedKey(created.api_key);
    },
    onError: (err) => setFormError((err as Error).message),
  });

  const rotateMutation = useMutation({
    mutationFn: (keyId: string) =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/api-keys/${keyId}/rotate`, ApiKeyCreatedSchema, {
        method: "POST",
      }),
    onSuccess: (rotated) => {
      void qc.invalidateQueries({ queryKey: ["api-keys", activeOrgId] });
      setCopied(false);
      setRevealedKey(rotated.api_key);
    },
  });

  const revokeMutation = useMutation({
    mutationFn: (keyId: string) =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/api-keys/${keyId}`, ApiKeySchema, {
        method: "DELETE",
      }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["api-keys", activeOrgId] }),
  });

  const handleCopy = async () => {
    if (!revealedKey) return;
    await navigator.clipboard.writeText(revealedKey);
    setCopied(true);
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    if (name.trim().length < 2) {
      setFormError("API key name must be at least 2 characters.");
      return;
    }
    createMutation.mutate();
  };

  return (
    <div>
      <PageHeader
        title="API Keys"
        description="Hashed developer bearer keys scoped to this organization. Plaintext keys are displayed strictly once."
        actions={
          <button
            type="button"
            className="btn-primary"
            disabled={!activeOrgId}
            onClick={() => setCreateOpen(true)}
          >
            <Plus className="h-4 w-4" />
            Create API key
          </button>
        }
      />

      {query.isLoading ? <LoadingState message="Loading API keys..." /> : null}
      {query.isError ? (
        <ErrorState message={(query.error as Error).message} onRetry={() => void query.refetch()} />
      ) : null}

      {query.data && query.data.length === 0 ? (
        <EmptyState
          title="No API keys yet"
          description="Create an API key to authenticate applications and run prompts in the Developer Playground."
          action={
            <button type="button" className="btn-primary" onClick={() => setCreateOpen(true)}>
              Create API key
            </button>
          }
        />
      ) : null}

      {query.data && query.data.length > 0 ? (
        <div className="card overflow-x-auto">
          <table className="min-w-full divide-y divide-slate-200 text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold uppercase tracking-wide text-slate-500">
              <tr>
                <th className="px-4 py-3">Name</th>
                <th className="px-4 py-3">Masked Key</th>
                <th className="px-4 py-3">Model Access</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Last Used</th>
                <th className="px-4 py-3 text-right">Actions</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {query.data.map((k) => (
                <tr key={k.id} className="hover:bg-slate-50/70">
                  <td className="px-4 py-3 font-medium text-slate-900">{k.name}</td>
                  <td className="px-4 py-3 font-mono text-xs text-slate-600">{k.masked_key}</td>
                  <td className="px-4 py-3 text-xs text-slate-600">
                    {k.allowed_models ? k.allowed_models.join(", ") : "All org models"}
                  </td>
                  <td className="px-4 py-3">
                    <StatusBadge
                      label={k.revoked_at ? "Revoked" : "Active"}
                      tone={k.revoked_at ? "danger" : "success"}
                    />
                  </td>
                  <td className="px-4 py-3 text-xs text-slate-500">
                    {formatDateTime(k.last_used_at)}
                  </td>
                  <td className="px-4 py-3 text-right">
                    {!k.revoked_at ? (
                      <div className="inline-flex gap-2">
                        <button
                          type="button"
                          className="btn-secondary text-xs"
                          disabled={rotateMutation.isPending}
                          onClick={() => rotateMutation.mutate(k.id)}
                        >
                          <RefreshCw className="h-3.5 w-3.5" />
                          Rotate
                        </button>
                        <button
                          type="button"
                          className="btn-danger text-xs"
                          disabled={revokeMutation.isPending}
                          onClick={() => revokeMutation.mutate(k.id)}
                        >
                          Revoke
                        </button>
                      </div>
                    ) : (
                      <span className="text-xs text-slate-400">—</span>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : null}

      <Modal title="Create developer API key" open={createOpen} onClose={() => setCreateOpen(false)}>
        <form onSubmit={handleSubmit} className="space-y-4">
          {formError ? (
            <p role="alert" className="rounded-lg bg-rose-50 px-3 py-2 text-xs text-rose-700">
              {formError}
            </p>
          ) : null}
          <div>
            <label htmlFor="key-name" className="label">
              Key Name
            </label>
            <input
              id="key-name"
              className="input"
              value={name}
              onChange={(e) => setName(e.target.value)}
              placeholder="Production Web App"
              required
            />
          </div>
          <div>
            <label htmlFor="key-models" className="label">
              Allowed Models (optional, comma-separated)
            </label>
            <input
              id="key-models"
              className="input font-mono text-xs"
              value={allowedModelsText}
              onChange={(e) => setAllowedModelsText(e.target.value)}
              placeholder="Leave blank for all models, or e.g. gpt-4o-mini, gemini-2.0-flash"
            />
          </div>
          <div>
            <label htmlFor="key-rpm" className="label">
              RPM Override (optional)
            </label>
            <input
              id="key-rpm"
              type="number"
              min={1}
              className="input"
              value={rpmOverride}
              onChange={(e) => setRpmOverride(e.target.value)}
              placeholder="Default org limit"
            />
          </div>
          <div className="flex justify-end gap-2 pt-2">
            <button type="button" className="btn-secondary" onClick={() => setCreateOpen(false)}>
              Cancel
            </button>
            <button type="submit" className="btn-primary" disabled={createMutation.isPending}>
              {createMutation.isPending ? "Creating..." : "Generate key"}
            </button>
          </div>
        </form>
      </Modal>

      <Modal
        title="Copy your new API key"
        open={Boolean(revealedKey)}
        onClose={() => setRevealedKey(null)}
      >
        <div className="space-y-4">
          <div className="flex items-start gap-2 rounded-lg border border-amber-200 bg-amber-50 p-3 text-xs text-amber-800">
            <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0" />
            <p>This secret key will not be shown again. Store it securely in your environment.</p>
          </div>
          <div className="flex items-center gap-2 rounded-lg border border-slate-300 bg-slate-50 p-3">
            <code className="flex-1 break-all font-mono text-xs text-slate-900">{revealedKey}</code>
            <button type="button" onClick={() => void handleCopy()} className="btn-secondary shrink-0">
              {copied ? <Check className="h-4 w-4 text-emerald-600" /> : <Copy className="h-4 w-4" />}
              {copied ? "Copied" : "Copy"}
            </button>
          </div>
          <div className="flex justify-end">
            <button type="button" className="btn-primary" onClick={() => setRevealedKey(null)}>
              I have saved this key
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
