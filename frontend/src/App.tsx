import { BrowserRouter, Link, Route, Routes } from 'react-router-dom';
import { AuthProvider } from './auth/AuthContext';
import { RequireAuth, RequireBusiness, RequirePerm } from './auth/Guards';
import { Layout, Page } from './components/Layout';
import { ToastProvider } from './components/Toast';
import { AssistantPage } from './pages/Assistant';
import { ForgotPasswordPage, LoginPage, ResetPasswordPage, SignupPage } from './pages/Auth';
import { InvitePage } from './pages/Invite';
import { OnboardingPage } from './pages/Onboarding';
import { SettingsPage } from './pages/Settings';
import { TeamPage } from './pages/Team';
import { DashboardPage } from './pages/Dashboard';
import { ForecastPage } from './pages/Forecast';
import { InventoryPage } from './pages/Inventory';
import { PurchaseOrdersPage } from './pages/PurchaseOrders';
import { ReorderPage } from './pages/Reorder';
import { ReportsPage } from './pages/Reports';
import { SalesPage } from './pages/Sales';
import { SimulatorPage } from './pages/Simulator';
import { SuppliersPage } from './pages/Suppliers';

function NotFound() {
  return (
    <Page title="Page not found">
      <div className="notfound">
        <div>
          <h2>We couldn't find that page.</h2>
          <p className="muted" style={{ margin: '6px 0 14px' }}>
            The link may be out of date.
          </p>
          <Link className="btn btn-primary" to="/">
            Go to dashboard
          </Link>
        </div>
      </div>
    </Page>
  );
}

export function AppRoutes() {
  return (
    <Routes>
      <Route path="login" element={<LoginPage />} />
      <Route path="signup" element={<SignupPage />} />
      <Route path="forgot-password" element={<ForgotPasswordPage />} />
      <Route path="reset-password" element={<ResetPasswordPage />} />
      <Route path="invite" element={<InvitePage />} />
      <Route element={<RequireAuth />}>
        <Route path="onboarding" element={<OnboardingPage />} />
        <Route element={<RequireBusiness />}>
          <Route element={<Layout />}>
            <Route index element={<DashboardPage />} />
            <Route path="inventory" element={<InventoryPage />} />
            <Route path="sales" element={<SalesPage />} />
            <Route path="purchase-orders" element={<PurchaseOrdersPage />} />
            <Route path="suppliers" element={<SuppliersPage />} />
            <Route
              path="reorder"
              element={
                <RequirePerm perm="manage_purchasing" title="Reorder planner">
                  <ReorderPage />
                </RequirePerm>
              }
            />
            <Route path="forecast" element={<ForecastPage />} />
            <Route
              path="simulator"
              element={
                <RequirePerm perm="view_analytics" title="What-if simulator">
                  <SimulatorPage />
                </RequirePerm>
              }
            />
            <Route
              path="reports"
              element={
                <RequirePerm perm="view_analytics" title="Reports">
                  <ReportsPage />
                </RequirePerm>
              }
            />
            <Route path="assistant" element={<AssistantPage />} />
            <Route
              path="team"
              element={
                <RequirePerm perm="manage_team" title="Team">
                  <TeamPage />
                </RequirePerm>
              }
            />
            <Route path="settings" element={<SettingsPage />} />
            <Route path="*" element={<NotFound />} />
          </Route>
        </Route>
      </Route>
    </Routes>
  );
}

export function App() {
  return (
    <ToastProvider>
      <AuthProvider>
        <BrowserRouter>
          <AppRoutes />
        </BrowserRouter>
      </AuthProvider>
    </ToastProvider>
  );
}
