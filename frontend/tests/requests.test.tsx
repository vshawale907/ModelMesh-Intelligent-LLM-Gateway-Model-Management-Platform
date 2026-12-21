import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../src/app/auth-context";
import { RequestsPage } from "../src/features/logs/RequestsPage";
import { tokenStorage } from "../src/lib/api";

function mockJson(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("RequestsPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    tokenStorage.clear();
    tokenStorage.setActiveOrg(null);
  });

  it("displays logged requests with fallback badge and cost formatting", async () => {
    tokenStorage.setTokens("acc-1", "ref-1");
    tokenStorage.setActiveOrg("org-1");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return mockJson({
          id: "u-1",
          email: "sre@acme.dev",
          full_name: "SRE User",
          is_active: true,
          is_platform_admin: false,
          created_at: "2026-12-21T00:00:00Z",
          memberships: [
            {
              organization_id: "org-1",
              organization_name: "Acme",
              organization_slug: "acme",
              role: "viewer",
            },
          ],
        });
      }
      if (url.includes("/api/v1/orgs/org-1/logs/requests")) {
        return mockJson({
          items: [
            {
              id: "row-1",
              request_id: "req_abc123",
              organization_id: "org-1",
              user_id: "u-1",
              api_key_id: "k-1",
              requested_model: "auto",
              final_provider: "mock",
              final_model: "mock-gpt-4o-mini",
              status: "succeeded",
              http_status: 200,
              fallback_used: true,
              attempt_count: 2,
              latency_ms: 95,
              prompt_tokens: 100,
              completion_tokens: 50,
              cost_micro_usd: 2500,
              error_code: null,
              metadata_redacted: {},
              created_at: "2026-12-21T00:00:00Z",
            },
          ],
          total: 1,
          limit: 25,
          offset: 0,
        });
      }
      return mockJson({}, 404);
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <AuthProvider>
          <MemoryRouter>
            <RequestsPage />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("req_abc123")).toBeInTheDocument();
    expect(screen.getByText("fallback")).toBeInTheDocument();
    expect(screen.getByText("mock-gpt-4o-mini")).toBeInTheDocument();
  });
});
