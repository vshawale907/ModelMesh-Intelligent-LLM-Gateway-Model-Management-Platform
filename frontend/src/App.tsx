import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { AuthProvider, useAuth } from "./app/auth-context";
import { AppLayout } from "./app/Layout";
import { LoadingState } from "./components/ui";
import { ApiKeysPage } from "./features/api-keys/ApiKeysPage";
import { LoginPage, RegisterPage } from "./features/auth/AuthPages";
import { BenchmarksPage } from "./features/benchmarks/BenchmarksPage";
import { BudgetsPage } from "./features/budgets/BudgetsPage";
import { RequestDetailPage } from "./features/logs/RequestDetailPage";
import { RequestsPage } from "./features/logs/RequestsPage";
import { ModelsPage } from "./features/models/ModelsPage";
import { DashboardPage } from "./features/overview/DashboardPage";
import { PlaygroundPage } from "./features/playground/PlaygroundPage";
import { ProvidersPage } from "./features/providers/ProvidersPage";
import { RoutingPage } from "./features/routing/RoutingPage";
import { SettingsPage } from "./features/settings/SettingsPage";
import { UsagePage } from "./features/usage/UsagePage";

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
        </BrowserRouter>
      </AuthProvider>
    </QueryClientProvider>
  );
}
