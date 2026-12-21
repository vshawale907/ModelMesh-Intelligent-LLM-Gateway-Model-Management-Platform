import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../src/app/auth-context";
import { BenchmarksPage } from "../src/features/benchmarks/BenchmarksPage";
import { tokenStorage } from "../src/lib/api";

function mockJson(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("BenchmarksPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    tokenStorage.clear();
    tokenStorage.setActiveOrg(null);
  });

  it("lists suites and renders real benchmark comparison table after run", async () => {
    tokenStorage.setTokens("acc-1", "ref-1");
    tokenStorage.setActiveOrg("org-1");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input, init) => {
      const url = String(input);
      if (url.endsWith("/api/v1/auth/me")) {
        return mockJson({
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
              role: "developer",
            },
          ],
        });
      }
      if (url.endsWith("/api/v1/orgs/org-1/benchmarks/suites")) {
        return mockJson([
          {
            id: "s-1",
            organization_id: "org-1",
            name: "Geography Eval",
            description: "Exact match",
            prompts_json: [{ prompt_id: "p1" }],
            created_at: "2026-12-21T00:00:00Z",
          },
        ]);
      }
      if (url.endsWith("/api/v1/orgs/org-1/benchmarks/runs") && init?.method === "POST") {
        return mockJson(
          {
            id: "r-1",
            suite_id: "s-1",
            status: "completed",
            targets: [{ provider: "mock", model: "mock-gpt-4o-mini" }],
            started_at: "2026-12-21T00:00:00Z",
            completed_at: "2026-12-21T00:00:01Z",
            created_at: "2026-12-21T00:00:00Z",
            summaries: [
              {
                provider: "mock",
                model: "mock-gpt-4o-mini",
                total_items: 1,
                succeeded_items: 1,
                error_rate: 0,
                avg_latency_ms: 12,
                p95_latency_ms: 12,
                total_tokens: 18,
                total_estimated_cost_micro_usd: 150,
                avg_score: 1,
                exact_match_accuracy: 1,
              },
            ],
          },
          201,
        );
      }
      return mockJson({}, 404);
    });

    const user = userEvent.setup();
    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <AuthProvider>
          <MemoryRouter>
            <BenchmarksPage />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Geography Eval")).toBeInTheDocument();
    await user.click(screen.getByRole("button", { name: /^run$/i }));
    expect(await screen.findByText("Latest Comparison Results")).toBeInTheDocument();
    expect(screen.getByText("100.0%")).toBeInTheDocument();
    expect(screen.getByText("mock / mock-gpt-4o-mini")).toBeInTheDocument();
  });
});
