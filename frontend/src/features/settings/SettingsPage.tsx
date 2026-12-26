import { useState, type FormEvent } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Trash2 } from "lucide-react";
import { z } from "zod";
import { useAuth } from "../../app/auth-context";
import { PageHeader, StatusBadge } from "../../components/ui";
import { apiRequest } from "../../lib/api";
import { formatDateTime } from "../../lib/format";
import {
  AuditLogListSchema,
  OrganizationSchema,
  OrgMemberSchema,
} from "../../lib/schemas";

export function SettingsPage() {
  const { activeOrgId, setActiveOrgId, refreshProfile } = useAuth();
  const qc = useQueryClient();

  const [orgName, setOrgName] = useState("");
  const [orgSlug, setOrgSlug] = useState("");
  const [memberEmail, setMemberEmail] = useState("");
  const [memberRole, setMemberRole] = useState("developer");
  const [feedback, setFeedback] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const membersQuery = useQuery({
    queryKey: ["org-members", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/members`, z.array(OrgMemberSchema)),
  });

  const auditQuery = useQuery({
    queryKey: ["audit-logs", activeOrgId],
    enabled: Boolean(activeOrgId),
    queryFn: () =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/audit-logs?limit=10`, AuditLogListSchema),
  });

  const createOrgMutation = useMutation({
    mutationFn: () =>
      apiRequest("/api/v1/orgs", OrganizationSchema, {
        method: "POST",
        body: { name: orgName.trim(), slug: orgSlug.trim().toLowerCase() },
      }),
    onMutate: () => {
      setFeedback(null);
      setError(null);
    },
    onSuccess: async (org) => {
      await refreshProfile();
      setActiveOrgId(org.id);
      void qc.invalidateQueries({ queryKey: ["audit-logs", org.id] });
      setOrgName("");
      setOrgSlug("");
      setError(null);
      setFeedback(`Created organization "${org.name}".`);
    },
    onError: (err) => {
      setFeedback(null);
      setError((err as Error).message);
    },
  });

  const addMemberMutation = useMutation({
    mutationFn: () =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/members`, OrgMemberSchema, {
        method: "POST",
        body: { email: memberEmail.trim().toLowerCase(), role: memberRole },
      }),
    onMutate: () => {
      setFeedback(null);
      setError(null);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["org-members", activeOrgId] });
      void qc.invalidateQueries({ queryKey: ["audit-logs", activeOrgId] });
      setMemberEmail("");
      setError(null);
      setFeedback("Member added.");
    },
    onError: (err) => {
      setFeedback(null);
      setError((err as Error).message);
    },
  });

  const removeMemberMutation = useMutation({
    mutationFn: (userId: string) =>
      apiRequest(`/api/v1/orgs/${activeOrgId}/members/${userId}`, null, {
        method: "DELETE",
      }),
    onMutate: () => {
      setFeedback(null);
      setError(null);
    },
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["org-members", activeOrgId] });
      void qc.invalidateQueries({ queryKey: ["audit-logs", activeOrgId] });
      setFeedback("Member removed.");
    },
    onError: (err) => {
      setFeedback(null);
      setError((err as Error).message);
    },
  });

  const ownerCount = membersQuery.data?.filter((m) => m.role === "owner").length ?? 0;

  const handleCreateOrg = (e: FormEvent) => {
    e.preventDefault();
    createOrgMutation.mutate();
  };

  const handleAddMember = (e: FormEvent) => {
    e.preventDefault();
    addMemberMutation.mutate();
  };

  return (
    <div className="space-y-6">
      <PageHeader
        title="Organization Settings"
        description="Manage tenant organizations, RBAC memberships, and redacted security audit trails."
      />

      {feedback ? (
        <div className="rounded-lg border border-emerald-200 bg-emerald-50 px-4 py-2 text-sm text-emerald-800">
          {feedback}
        </div>
      ) : null}
      {error ? (
        <div role="alert" className="rounded-lg border border-rose-200 bg-rose-50 px-4 py-2 text-sm text-rose-700">
          {error}
        </div>
      ) : null}

      <div className="card p-5">
        <h2 className="mb-3 text-sm font-semibold text-slate-900">Create Organization</h2>
        <form onSubmit={handleCreateOrg} className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <input
            aria-label="Organization name"
            className="input"
            placeholder="Acme AI Labs"
            value={orgName}
            onChange={(e) => setOrgName(e.target.value)}
            required
          />
          <input
            aria-label="Organization slug"
            className="input font-mono text-xs"
            placeholder="acme-ai-labs"
            value={orgSlug}
            onChange={(e) => setOrgSlug(e.target.value)}
            required
          />
          <button type="submit" className="btn-primary" disabled={createOrgMutation.isPending}>
            <Plus className="h-4 w-4" />
            Create organization
          </button>
        </form>
      </div>

      {activeOrgId ? (
        <>
          <div className="card p-5">
            <h2 className="mb-1 text-sm font-semibold text-slate-900">Members &amp; Roles</h2>
            <p className="mb-3 text-xs text-slate-500">
              Only teammates who have already registered a ModelMesh account can be added by email.
            </p>
            <form onSubmit={handleAddMember} className="mb-4 grid grid-cols-1 gap-3 sm:grid-cols-3">
              <input
                aria-label="Member email"
                type="email"
                className="input"
                placeholder="teammate@company.com"
                value={memberEmail}
                onChange={(e) => setMemberEmail(e.target.value)}
                required
              />
              <select
                aria-label="Member role"
                className="input"
                value={memberRole}
                onChange={(e) => setMemberRole(e.target.value)}
              >
                <option value="viewer">viewer</option>
                <option value="developer">developer</option>
                <option value="admin">admin</option>
                <option value="owner">owner</option>
              </select>
              <button type="submit" className="btn-secondary" disabled={addMemberMutation.isPending}>
                Add member
              </button>
            </form>

            {membersQuery.data ? (
              <ul className="divide-y divide-slate-100 text-sm">
                {membersQuery.data.map((m) => {
                  const isLastOwner = m.role === "owner" && ownerCount <= 1;
                  return (
                    <li key={m.id} className="flex items-center justify-between py-2.5">
                      <div>
                        <p className="font-medium text-slate-900">{m.full_name ?? m.user_id}</p>
                        <p className="text-xs text-slate-500">{m.email ?? ""}</p>
                      </div>
                      <div className="flex items-center gap-2">
                        <StatusBadge label={m.role} tone="info" />
                        <button
                          type="button"
                          disabled={isLastOwner || removeMemberMutation.isPending}
                          title={isLastOwner ? "Cannot remove the last owner" : "Remove member"}
                          aria-label={`Remove ${m.email ?? m.user_id}`}
                          className="rounded p-1.5 text-slate-400 hover:bg-rose-50 hover:text-rose-600 disabled:cursor-not-allowed disabled:opacity-40 disabled:hover:bg-transparent disabled:hover:text-slate-400"
                          onClick={() => removeMemberMutation.mutate(m.user_id)}
                        >
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </div>
                    </li>
                  );
                })}
              </ul>
            ) : null}
          </div>

          <div className="card p-5">
            <h2 className="mb-3 text-sm font-semibold text-slate-900">Recent Audit Log</h2>
            {auditQuery.data && auditQuery.data.items.length > 0 ? (
              <ul className="divide-y divide-slate-100 text-xs">
                {auditQuery.data.items.map((item) => (
                  <li key={item.id} className="flex items-center justify-between py-2">
                    <div>
                      <span className="font-mono font-semibold text-slate-800">{item.action}</span>
                      <span className="ml-2 text-slate-500">{item.resource_type}</span>
                    </div>
                    <span className="text-slate-400">{formatDateTime(item.created_at)}</span>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-xs text-slate-400">No audit events yet.</p>
            )}
          </div>
        </>
      ) : null}
    </div>
  );
}
