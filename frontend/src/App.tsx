import { Suspense, lazy } from "react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./app/auth-context";
import { AppLayout } from "./app/Layout";
import { LoadingState } from "./components/ui";
import { LoginPage, RegisterPage } from "./features/auth/AuthPages";

const DashboardPage = lazy(() =>
  import("./features/overview/DashboardPage").then((m) => ({ default: m.DashboardPage })),
);
const ProvidersPage = lazy(() =>
  import("./features/providers/ProvidersPage").then((m) => ({ default: m.ProvidersPage })),
);
const ModelsPage = lazy(() =>
  import("./features/models/ModelsPage").then((m) => ({ default: m.ModelsPage })),
);
const RoutingPage = lazy(() =>
  import("./features/routing/RoutingPage").then((m) => ({ default: m.RoutingPage })),
);
const ApiKeysPage = lazy(() =>
  import("./features/api-keys/ApiKeysPage").then((m) => ({ default: m.ApiKeysPage })),
);
const BudgetsPage = lazy(() =>
  import("./features/budgets/BudgetsPage").then((m) => ({ default: m.BudgetsPage })),
);
const UsagePage = lazy(() =>
  import("./features/usage/UsagePage").then((m) => ({ default: m.UsagePage })),
);
const BenchmarksPage = lazy(() =>
  import("./features/benchmarks/BenchmarksPage").then((m) => ({ default: m.BenchmarksPage })),
);
const RequestsPage = lazy(() =>
  import("./features/logs/RequestsPage").then((m) => ({ default: m.RequestsPage })),
);
const RequestDetailPage = lazy(() =>
  import("./features/logs/RequestDetailPage").then((m) => ({ default: m.RequestDetailPage })),
);
const PlaygroundPage = lazy(() =>
  import("./features/playground/PlaygroundPage").then((m) => ({ default: m.PlaygroundPage })),
);
const SettingsPage = lazy(() =>
  import("./features/settings/SettingsPage").then((m) => ({ default: m.SettingsPage })),
);

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      staleTime: 15_000,
      retry: 1,
    },
  },
});

function ProtectedRoute({ children }: { children: React.ReactNode }) {
  const { user, isLoading } = useAuth();
  if (isLoading) {
    return (
      <div className="p-8">
        <LoadingState message="Verifying session..." />
      </div>
    );
  }
  if (!user) return <Navigate to="/login" replace />;
  return <>{children}</>;
}

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <AuthProvider>
        <BrowserRouter>
          <Suspense
            fallback={
              <div className="p-8">
                <LoadingState message="Loading view..." />
              </div>
            }
          >
            <Routes>
            <Route path="/login" element={<LoginPage />} />
            <Route path="/register" element={<RegisterPage />} />
            <Route
              element={
                <ProtectedRoute>
                  <AppLayout />
                </ProtectedRoute>
              }
            >
              <Route path="/" element={<DashboardPage />} />
              <Route path="/providers" element={<ProvidersPage />} />
              <Route path="/models" element={<ModelsPage />} />
              <Route path="/routing" element={<RoutingPage />} />
              <Route path="/api-keys" element={<ApiKeysPage />} />
              <Route path="/budgets" element={<BudgetsPage />} />
              <Route path="/usage" element={<UsagePage />} />
              <Route path="/benchmarks" element={<BenchmarksPage />} />
              <Route path="/requests" element={<RequestsPage />} />
              <Route path="/requests/:requestId" element={<RequestDetailPage />} />
              <Route path="/playground" element={<PlaygroundPage />} />
              <Route path="/settings" element={<SettingsPage />} />
            </Route>
            <Route path="*" element={<Navigate to="/" replace />} />
            </Routes>
          </Suspense>
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
