import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";
import { AuthProvider } from "../src/app/auth-context";
import { ProvidersPage } from "../src/features/providers/ProvidersPage";
import { tokenStorage } from "../src/lib/api";

function mockJson(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

describe("ProvidersPage", () => {
  afterEach(() => {
    vi.restoreAllMocks();
    tokenStorage.clear();
    tokenStorage.setActiveOrg(null);
  });

  it("renders provider health, capability badges, and read-only state for non-admins", async () => {
    tokenStorage.setTokens("acc-1", "ref-1");
    tokenStorage.setActiveOrg("org-1");

    vi.spyOn(globalThis, "fetch").mockImplementation(async (input) => {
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
      if (url.endsWith("/api/v1/providers")) {
        return mockJson([
          {
            id: "p-1",
            slug: "anthropic",
            display_name: "Anthropic",
            base_url: "https://api.anthropic.com/v1",
            is_enabled: true,
            is_local: false,
            healthy: true,
            health_detail: "ok",
            latency_ms: 42,
            capabilities: { chat_completions: true, streaming: true, json_mode: false },
          },
        ]);
      }
      return mockJson({}, 404);
    });

    const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
    render(
      <QueryClientProvider client={client}>
        <AuthProvider>
          <MemoryRouter>
            <ProvidersPage />
          </MemoryRouter>
        </AuthProvider>
      </QueryClientProvider>,
    );

    expect(await screen.findByText("Anthropic")).toBeInTheDocument();
    expect(screen.getByText("Healthy")).toBeInTheDocument();
    expect(screen.getByText("streaming")).toBeInTheDocument();
    expect(screen.getByText("Read-only (admin toggle)")).toBeInTheDocument();
  });
});
