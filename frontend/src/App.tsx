import { BrowserRouter, Navigate, Route, Routes } from "react-router-dom";
import { Layout } from "./components/Layout";
import { AuthProvider, useAuth } from "./context/AuthContext";
import { AuthPage } from "./pages/AuthPage";
import { BeneficiariesPage } from "./pages/BeneficiariesPage";
import { DashboardPage } from "./pages/DashboardPage";
import { HistoryPage } from "./pages/HistoryPage";
import { KycPage } from "./pages/KycPage";
import { RuleBuilderPage } from "./pages/RuleBuilderPage";
import { SettingsPage } from "./pages/SettingsPage";

function ProtectedRoutes() {
  const { session, loading, profileError, refreshProfile } = useAuth();

  if (loading) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", color: "var(--navy-900)" }}>
        <p role="status">Loading your PaySplit workspace…</p>
      </div>
    );
  }

  if (!session) {
    return <Navigate to="/login" replace />;
  }

  if (profileError) {
    return (
      <div style={{ minHeight: "100vh", display: "grid", placeItems: "center", padding: "1.5rem" }}>
        <div className="card" style={{ maxWidth: "460px" }}>
          <h2 className="card-title">Connection Issue</h2>
          <p style={{ color: "var(--ink-700)" }}>{profileError}</p>
          <button type="button" className="btn btn-primary" onClick={() => void refreshProfile()}>
            Retry
          </button>
        </div>
      </div>
    );
  }

  return <Layout />;
}

export function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<AuthPage mode="login" />} />
          <Route path="/signup" element={<AuthPage mode="signup" />} />
          <Route element={<ProtectedRoutes />}>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/rules" element={<RuleBuilderPage />} />
            <Route path="/beneficiaries" element={<BeneficiariesPage />} />
            <Route path="/history" element={<HistoryPage />} />
            <Route path="/kyc" element={<KycPage />} />
            <Route path="/settings" element={<SettingsPage />} />
          </Route>
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
