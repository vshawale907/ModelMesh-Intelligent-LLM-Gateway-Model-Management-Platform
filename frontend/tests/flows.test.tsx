import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../src/app/auth-context";
import { ApiKeysPage } from "../src/features/api-keys/ApiKeysPage";
import { LoginPage } from "../src/features/auth/AuthPages";
import { BudgetsPage } from "../src/features/budgets/BudgetsPage";
import { PlaygroundPage } from "../src/features/playground/PlaygroundPage";
import { tokenStorage } from "../src/lib/api";

function renderWithApp(initialPath: string, element: React.ReactNode) {
  const client = new QueryClient({
    defaultOptions: { queries: { retry: false } },
  });
  return render(
    <QueryClientProvider client={client}>
      <AuthProvider>
        <MemoryRouter initialEntries={[initialPath]}>
          <Routes>
            <Route path={initialPath} element={element} />
            <Route path="/" element={<div>Dashboard Home</div>} />
          </Routes>
        </MemoryRouter>
      </AuthProvider>
    </QueryClientProvider>,
  );
}

function mockJson(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

const SAMPLE_USER = {
  id: "u-1",
  email: "dev@acme.dev",
  full_name: "Ada Dev",
  is_active: true,
  is_platform_admin: false,
  created_at: "2026-12-21T00:00:00Z",
  memberships: [
    {
      organization_id: "org-1",
      organization_name: "Acme",
      organization_slug: "acme",
      role: "owner",
    },
  ],
};

describe("Dashboard critical user flows", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    tokenStorage.clear();
    tokenStorage.setActiveOrg(null);
  });

  it("validates login form client-side and signs in against real API shape", async () => {
    const fetchSpy = vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/login")) {
        return mockJson({
          access_token: "acc-1",
          refresh_token: "ref-1",
          token_type: "bearer",
          expires_in_seconds: 1800,
        });
      }
      if (url.endsWith("/api/v1/auth/me")) {
        return mockJson(SAMPLE_USER);
      }
      return mockJson({}, 404);
    });

    const user = userEvent.setup();
    renderWithApp("/login", <LoginPage />);

    await user.type(screen.getByLabelText(/email/i), "not-an-email");
    await user.type(screen.getByLabelText(/password/i), "secret");
    await user.click(screen.getByRole("button", { name: /sign in/i }));
    expect(await screen.findByRole("alert")).toHaveTextContent(/valid email/i);

    await user.clear(screen.getByLabelText(/email/i));
    await user.type(screen.getByLabelText(/email/i), "dev@acme.dev");
    await user.click(screen.getByRole("button", { name: /sign in/i }));

    await waitFor(() => expect(screen.getByText("Dashboard Home")).toBeInTheDocument());
    expect(fetchSpy).toHaveBeenCalledWith(
      expect.stringContaining("/api/v1/auth/login"),
      expect.objectContaining({ method: "POST" }),
    );
  });

  it("creates an API key and reveals the plaintext secret strictly once", async () => {
    tokenStorage.setTokens("acc-1", "ref-1");
    tokenStorage.setActiveOrg("org-1");

    let keys: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) return mockJson(SAMPLE_USER);
      if (url.endsWith("/api/v1/orgs/org-1/api-keys") && (!init?.method || init.method === "GET")) {
        return mockJson(keys);
      }
      if (url.endsWith("/api/v1/orgs/org-1/api-keys") && init?.method === "POST") {
        const base = {
          id: "k-1",
          organization_id: "org-1",
          created_by_user_id: "u-1",
          name: "CLI Key",
          masked_key: "mm_live_ab12cd34****",
          scopes: ["chat:completions", "models:read"],
          allowed_models: null,
          rate_limit_rpm_override: null,
          rate_limit_tpm_override: null,
          expires_at: null,
          last_used_at: null,
          revoked_at: null,
          created_at: "2026-12-21T00:00:00Z",
        };
        keys = [base];
        return mockJson({ ...base, api_key: "mm_live_ab12cd34_secret999" }, 201);
      }
      return mockJson({}, 404);
    });

    const user = userEvent.setup();
    renderWithApp("/api-keys", <ApiKeysPage />);

    await user.click((await screen.findAllByRole("button", { name: /create api key/i }))[0]!);
    await user.type(screen.getByLabelText(/key name/i), "CLI Key");
    await user.click(screen.getByRole("button", { name: /generate key/i }));

    expect(await screen.findByText("mm_live_ab12cd34_secret999")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /i have saved this key/i }));
    await waitFor(() =>
      expect(screen.queryByText("mm_live_ab12cd34_secret999")).not.toBeInTheDocument(),
    );
    expect(screen.getByText("mm_live_ab12cd34****")).toBeInTheDocument();
  });

  it("configures a hard budget and displays utilization", async () => {
    tokenStorage.setTokens("acc-1", "ref-1");
    tokenStorage.setActiveOrg("org-1");

    let budgets: unknown[] = [];
    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) return mockJson(SAMPLE_USER);
      if (url.endsWith("/api/v1/orgs/org-1/budgets") && (!init?.method || init.method === "GET")) {
        return mockJson(budgets);
      }
      if (url.endsWith("/api/v1/orgs/org-1/budgets") && init?.method === "POST") {
        const created = {
          id: "b-1",
          organization_id: "org-1",
          user_id: null,
          period: "monthly",
          limit_micro_usd: 25_000_000,
          spent_micro_usd: 5_000_000,
          reserved_micro_usd: 0,
          period_start: "2026-12-01T00:00:00Z",
          period_end: "2027-01-01T00:00:00Z",
          hard_limit: true,
          alert_threshold_pct: 80,
          updated_at: "2026-12-21T00:00:00Z",
        };
        budgets = [created];
        return mockJson(created, 201);
      }
      return mockJson({}, 404);
    });

    const user = userEvent.setup();
    renderWithApp("/budgets", <BudgetsPage />);

    await user.click(await screen.findByRole("button", { name: /new budget/i }));
    await user.click(screen.getByRole("button", { name: /save budget/i }));

    expect(await screen.findByText(/\$5\.00 spent/i)).toBeInTheDocument();
    expect(screen.getByText(/20% utilized/i)).toBeInTheDocument();
  });

  it("submits a playground prompt and displays provider, tokens, cost, and fallback trace", async () => {
    tokenStorage.setTokens("acc-1", "ref-1");
    tokenStorage.setActiveOrg("org-1");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) return mockJson(SAMPLE_USER);
      if (url.endsWith("/api/v1/models")) return mockJson([]);
      if (url.endsWith("/api/v1/orgs/org-1/playground/chat") && init?.method === "POST") {
        return mockJson({
          request_id: "req_pg_1",
          provider: "gemini",
          model: "gemini-2.0-flash",
          content: "Fallback answer from Gemini!",
          finish_reason: "stop",
          prompt_tokens: 10,
          completion_tokens: 5,
          total_tokens: 15,
          estimated_cost_micro_usd: 300,
          latency_ms: 185,
          fallback_used: true,
          attempts: [
            {
              attempt_number: 1,
              provider: "openai",
              model: "gpt-4o-mini",
              outcome: "retryable_error",
              latency_ms: 90,
              is_retry: false,
              is_fallback: false,
              failure_category: "rate_limit",
              error_message_safe: "Rate limited",
            },
            {
              attempt_number: 2,
              provider: "gemini",
              model: "gemini-2.0-flash",
              outcome: "success",
              latency_ms: 95,
              is_retry: false,
              is_fallback: true,
              failure_category: null,
              error_message_safe: null,
            },
          ],
        });
      }
      return mockJson({}, 404);
    });

    const user = userEvent.setup();
    renderWithApp("/playground", <PlaygroundPage />);

    await user.type(screen.getByLabelText(/user prompt/i), "Explain ModelMesh fallback.");
    await user.click(screen.getByRole("button", { name: /run completion/i }));

    expect(await screen.findByText("Fallback answer from Gemini!")).toBeInTheDocument();
    expect(screen.getByText("Fallback used")).toBeInTheDocument();
    expect(screen.getByText("gemini / gemini-2.0-flash")).toBeInTheDocument();
    expect(screen.getByText("$0.0003")).toBeInTheDocument();
    expect(screen.getByText(/#2 gemini:gemini-2\.0-flash/i)).toBeInTheDocument();
  });
});
